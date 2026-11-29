# Aquaworld IA — consignes pour les agents de développement

Ces consignes valent pour tout agent (Claude Code, Codex…) qui modifie cette app. Le mode d'emploi et l'historique
des fonctions sont dans `README.md`.

## Tenir l'assistant à jour (règle du propriétaire, 29/11/2026)

« À chaque fois que je corrige ou j'améliore une fonctionnalité, le chatbot s'actualise pour avoir la capacité
d'inclure ça. »

Les pages **Documents produit IA** et **Studio emballage** ont un assistant (`aquaworld_ia/assistant/`) qui guide
les employés. Une correction ou une amélioration de ces écrans n'est terminée que lorsque l'assistant la connaît :

1. Décrire l'évolution dans `README.md`, section de l'outil, en mots d'utilisateur. L'assistant y cherche le détail.
2. Corriger `aquaworld_ia/assistant/notices/<outil>.md` si une étape, un bouton, une règle ou un coût change
   (notice courte : le détail va dans le README).
3. Classer toute nouvelle fonction `@frappe.whitelist` de l'écran dans `aquaworld_ia/assistant/couverture.py` ;
   lui donner une lecture (`lecture.py`) ou une action à confirmer (`actions.py`) si un employé peut la demander.
4. À chaque changement de version : relire les notices, puis reporter la version dans `NOTICES_RELUES_POUR`.

`aquaworld_ia/tests/test_assistant_notices.py` échoue tant que ce n'est pas fait. Détail : README, « Tenir
l'assistant à jour ».

Garde-fous de l'assistant à ne pas défaire : le modèle n'écrit jamais (il prépare, l'employé confirme) ; toute
lecture passe par les droits de l'utilisateur ; modèle économique imposé et budget propre ; aucun appel OpenAI hors
de `ia/chat.py` et `ia/images.py`.

## Tests

```
../../env/bin/python -m unittest discover -s aquaworld_ia/tests -t .      # depuis le dossier de l'app, sans site
node --test aquaworld_ia/tests/test_studio_emballage.js
```

Ne jamais lancer `bench run-tests` sur un site de travail : il réinitialise des données (prix d'articles).
La production tourne en Python 3.11.
