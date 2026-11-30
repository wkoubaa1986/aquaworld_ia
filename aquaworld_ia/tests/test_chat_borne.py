"""Journal durable de l’assistant : aucun appel externe ni accès DB réel."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import frappe

from aquaworld_ia.ia import chat


class FakeDatabase:
    def __init__(self, events):
        self.events = events
        self.pending = {}
        self.durable = {}
        self.fail_reservation = False
        self.fail_finalization = False

    def set_value(self, doctype, name, values):
        assert doctype == "Journal IA" and name == "JOURNAL-1"
        if self.fail_reservation and "statut" not in values:
            raise RuntimeError("reservation write failed")
        if self.fail_finalization and "statut" in values:
            raise RuntimeError("final journal write failed")
        self.events.append(("update", deepcopy(values)))
        self.pending.update(values)

    def commit(self):
        self.events.append(("commit", deepcopy(self.pending)))
        self.durable = deepcopy(self.pending)

    def rollback(self):
        self.events.append(("rollback",))
        self.pending = deepcopy(self.durable)


class TestBoundedChatJournal(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.db = FakeDatabase(self.events)
        self.frappe = SimpleNamespace(db=self.db, throw=Mock(side_effect=frappe.ValidationError), log_error=Mock())
        self.enterContext(patch.object(chat, "frappe", self.frappe))
        self.enterContext(patch.object(chat, "_", side_effect=lambda value: value))
        self.enterContext(patch.object(chat, "reglages", return_value=SimpleNamespace()))
        self.client = Mock()
        self.client.with_options.return_value = self.client
        self.enterContext(patch.object(chat, "client_et_modele", return_value=(self.client, "unused", None)))
        self.usage = SimpleNamespace(prompt_tokens=3000, completion_tokens=1000)
        self.response = SimpleNamespace(usage=self.usage, choices=[SimpleNamespace(
            finish_reason="stop", message=SimpleNamespace(refusal=None, content='{"answer":"Bonjour"}'))])

        def reserve(**kwargs):
            self.events.append(("reserve", kwargs))
            self.db.pending = {"cout_estime": 0, "statut": "Erreur", "erreur": kwargs["erreur"]}
            return "JOURNAL-1"

        def create(**kwargs):
            self.events.append(("api", kwargs))
            self.assertEqual(self.db.durable["cout_estime"], 0.01)
            self.assertEqual(self.db.durable["usage_inconnu"], 1)
            return self.response

        self.reserve = self.enterContext(patch.object(chat.journal, "enregistrer", side_effect=reserve))
        self.client.chat.completions.create.side_effect = create

    def call(self, trace=None):
        return chat.chat_json_borne([{"role": "user", "content": "Explique cet écran"}],
            fonctionnalite="Assistant pilotage stock achats", modele="gpt-6-luna",
            schema={"type": "object"}, max_completion_tokens=1000, trace=trace)

    def test_reservation_is_committed_before_api_then_same_row_gets_real_usage(self):
        self.assertEqual(self.call(), {"answer": "Bonjour"})
        names = [event[0] for event in self.events]
        self.assertLess(names.index("reserve"), names.index("api"))
        self.assertLess(names.index("commit"), names.index("api"))
        self.reserve.assert_called_once()
        self.assertEqual(self.db.durable["jetons_entree"], 3000)
        self.assertEqual(self.db.durable["jetons_sortie"], 1000)
        self.assertEqual(self.db.durable["cout_estime"], 0.0008)
        self.assertEqual(self.db.durable["usage_inconnu"], 0)
        self.assertEqual(self.db.durable["statut"], "OK")
        self.assertIsNone(self.db.durable["erreur"])
        self.client.with_options.assert_called_once_with(timeout=30.0, max_retries=0)
        request = self.client.chat.completions.create.call_args.kwargs
        self.assertEqual(request["max_completion_tokens"], 1000)
        self.assertEqual(request["reasoning_effort"], "none")
        self.assertFalse(request["store"])

    def test_no_reservation_means_no_external_call(self):
        self.reserve.side_effect = None
        self.reserve.return_value = None
        with self.assertRaises(frappe.ValidationError):
            self.call()
        self.client.chat.completions.create.assert_not_called()
        self.assertNotIn("api", [event[0] for event in self.events])

    def test_reservation_write_or_commit_failure_blocks_external_call(self):
        self.db.fail_reservation = True
        with self.assertRaises(RuntimeError):
            self.call()
        self.client.chat.completions.create.assert_not_called()
        self.db.fail_reservation = False
        with patch.object(self.db, "commit", side_effect=RuntimeError("commit failed")), self.assertRaises(RuntimeError):
            self.call()
        self.client.chat.completions.create.assert_not_called()

    def test_missing_or_partial_usage_keeps_conservative_reserved_cost(self):
        for usage in (None, SimpleNamespace(), SimpleNamespace(prompt_tokens=3000)):
            with self.subTest(usage=usage):
                self.response.usage = usage
                self.call()
                self.assertEqual(self.db.durable["cout_estime"], 0.01)
                self.assertEqual(self.db.durable["usage_inconnu"], 1)
                self.assertEqual(self.db.durable["statut"], "OK")

    def test_provider_error_keeps_reservation_and_logs_only_exception_type(self):
        self.client.chat.completions.create.side_effect = RuntimeError("provider-key-and-private-body")
        with self.assertRaisesRegex(RuntimeError, "provider-key"):
            self.call()
        self.assertEqual(self.db.durable["cout_estime"], 0.01)
        self.assertEqual(self.db.durable["usage_inconnu"], 1)
        self.assertEqual(self.db.durable["statut"], "Erreur")
        self.assertEqual(self.db.durable["erreur"], "RuntimeError")
        self.assertNotIn("provider-key", json.dumps(self.db.durable))

    def test_invalid_json_still_records_billable_usage(self):
        self.response.choices[0].message.content = "not-json"
        with self.assertRaises(json.JSONDecodeError):
            self.call()
        self.assertEqual(self.db.durable["cout_estime"], 0.0008)
        self.assertEqual(self.db.durable["statut"], "Erreur")
        self.assertEqual(self.db.durable["erreur"], "JSONDecodeError")

    def test_final_journal_failure_preserves_committed_reservation(self):
        self.db.fail_finalization = True
        self.assertEqual(self.call(), {"answer": "Bonjour"})
        self.assertEqual(self.db.durable["cout_estime"], 0.01)
        self.assertEqual(self.db.durable["usage_inconnu"], 1)
        self.assertEqual(self.db.durable["erreur"], "Appel en cours : coût provisoire réservé")
        self.assertEqual(self.db.pending, self.db.durable)
        self.frappe.log_error.assert_called_once_with(
            title="Journal IA : réservation conservée", message="RuntimeError")

    def test_trace_uses_server_journal_and_is_never_sent_to_model(self):
        trace = {"journal": "STALE"}
        self.response.choices[0].message.content = '{"answer":"Bonjour","journal":"FORGED"}'
        self.assertEqual(self.call(trace=trace)["journal"], "FORGED")
        self.assertEqual(trace, {"journal": "JOURNAL-1"})
        self.assertNotIn("trace", self.client.chat.completions.create.call_args.kwargs)
        self.assertNotIn("JOURNAL-1", json.dumps(self.client.chat.completions.create.call_args.kwargs))

    def test_trace_survives_provider_error_or_finalization_failure(self):
        trace = {}
        self.client.chat.completions.create.side_effect = RuntimeError("provider failed")
        with self.assertRaises(RuntimeError):
            self.call(trace=trace)
        self.assertEqual(trace, {"journal": "JOURNAL-1"})
        self.client.chat.completions.create.side_effect = None
        self.client.chat.completions.create.return_value = self.response
        self.db.fail_finalization = True
        self.call(trace=trace)
        self.assertEqual(trace, {"journal": "JOURNAL-1"})
        self.assertEqual(self.db.durable["usage_inconnu"], 1)

    def test_trace_is_empty_until_reservation_is_durable(self):
        trace = {"journal": "STALE"}
        self.db.fail_reservation = True
        with self.assertRaises(RuntimeError):
            self.call(trace=trace)
        self.assertEqual(trace, {})
        self.db.fail_reservation = False
        trace["journal"] = "STALE"
        with patch.object(self.db, "commit", side_effect=RuntimeError("commit failed")), self.assertRaises(RuntimeError):
            self.call(trace=trace)
        self.assertEqual(trace, {})
        self.client.chat.completions.create.assert_not_called()

    def test_native_journal_enum_accepts_assistant_feature(self):
        path = Path(__file__).parents[1] / "aquaworld_ia/doctype/journal_ia/journal_ia.json"
        schema = json.loads(path.read_text())
        field = next(field for field in schema["fields"] if field["fieldname"] == "fonctionnalite")
        self.assertIn("Assistant pilotage stock achats", field["options"].splitlines())


if __name__ == "__main__":
    unittest.main()
