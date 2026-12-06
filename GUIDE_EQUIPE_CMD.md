# EarthBlock (MultiSourceOracle) — Guide de démarrage équipe (Windows CMD)

Ce guide explique comment récupérer la version **EarthBlock** (UI/UX unifiée, recherche stricte UTC, thème Clair/Sombre, FR/EN et améliorations NLP), configurer **Disaster Relief** et tester le projet de bout en bout sous **Windows CMD**.

---

## 1. Récupérer la branche depuis GitHub

Ouvre **CMD** et place-toi dans ton dossier du projet :

```bat
cd /d CHEMIN_VERS\MultiSourceOracle
git fetch origin
git checkout -b feature/earthblock-ui-ux origin/feature/earthblock-ui-ux
```

*(Si tu es déjà sur la branche et veux juste récupérer les derniers commits :)*
```bat
git pull origin feature/earthblock-ui-ux
```

---

## 2. Mettre à jour les dépendances

Active ton environnement Python / Anaconda (ex. `conda activate mon_env` ou `call C:\Users\...\anaconda3\Scripts\activate.bat mon_env`), puis exécute :

```bat
pip install altair
cd blockchain
npm install
npx hardhat compile
cd ..
```

> Note : Si Hardhat affiche `No contracts to compile`, c'est normal — les contrats sont déjà compilés dans `blockchain\artifacts\`.

---

## 3. Configurer `.streamlit\secrets.toml` (Approbation + Admin Relief)

Tu as déjà `[human_approval]` et tes clés Ed25519 (`.pem`) stockées en dehors du dépôt Git.  
Pour activer le contrat **Disaster Relief** (étape 6), génère un mot de passe administrateur (minimum **14 caractères**) :

```bat
cd /d CHEMIN_VERS\MultiSourceOracle
python scripts\create_reviewer_password_hash.py
```

Copie le hash affiché (`pbkdf2_sha256$600000$...`) et ajoute la section `[relief_admin]` dans `.streamlit\secrets.toml` :

```toml
[human_approval]
password_hash = "TON_HASH_REVIEWER"
approver_label = "Authorized Reviewer"
private_key_path = "C:/Users/TON_USER/.mso_oracle_keys/approver_private.pem"
trusted_public_key_path = "C:/Users/TON_USER/.mso_oracle_keys/approver_public.pem"

[relief_admin]
password_hash = "COLLE_ICI_LE_HASH_ADMIN_GENERE"
administrator_label = "Local Relief Administrator"
```

*(Si tu n'as pas encore de clés `.pem`, génère-les hors du projet avec :)*
```bat
set PYTHONPATH=.
python -c "from oracle_service.approve import generate_keypair; from pathlib import Path; d=Path.home()/'.mso_oracle_keys'; d.mkdir(exist_ok=True); generate_keypair(d/'approver_private.pem', d/'approver_public.pem'); print('Cles creees dans:', d)"
```

---

## 4. Lancer l'application (3 terminaux CMD)

### Terminal 1 — Nœud Blockchain local (Hardhat)
Laisse ce terminal ouvert pendant toute la démonstration :
```bat
cd /d CHEMIN_VERS\MultiSourceOracle\blockchain
npx hardhat node
```

### Terminal 2 — Ollama (uniquement si tu lances une nouvelle analyse LIVE)
```bat
ollama pull qwen3.5:4b
ollama serve
```
*(Si `ollama serve` indique que le port `11434` est déjà utilisé, Ollama tourne déjà en arrière-plan.)*

### Terminal 3 — Déploiement des contrats + Interface Web EarthBlock
Dans ton environnement Python / Anaconda activé :
```bat
cd /d CHEMIN_VERS\MultiSourceOracle
set PYTHONPATH=.
python scripts\deploy_local_oracle.py
python scripts\deploy_local_relief.py
streamlit run web\app.py
```

> **Important :** À chaque fois que tu redémarres `npx hardhat node` (Terminal 1), il faut ré-exécuter `python scripts\deploy_local_oracle.py` puis `python scripts\deploy_local_relief.py`.

L'interface s'ouvre sur `http://localhost:8501`.

---

## 5. Scénario de test complet (de la recherche jusqu'à Relief)

### Exemple 1 — Séisme d'Al Haouz, Maroc (`us7000kufc`)
Dans **1 · Recherche & Analyse** :
- **Méthode** : `Par localisation (Stricte)`
- **Lieu** : `Al Haouz, Maroc` → clique **Trouver le lieu**
- **Précision temporelle (UTC)** : `Heure UTC exacte (± tolérance)`
- **Date exacte (UTC)** : `2023/09/08`
- **Heure UTC cible** : `22:11` *(attention : heure locale Maroc 23:11 = `22:11 UTC`)*
- **Tolérance** : `± 1 h` | **Magnitude min** : `6.0` | **Magnitude max** : `7.5` | **Rayon** : `150 km`
- Clique **Rechercher les séismes (filtre strict)**, sélectionne `us7000kufc`, puis clique **Analyser le séisme sélectionné**.

### Exemple 2 — Séisme de Yelizovo, Russie (`us6000ue3p`, test des collisions même jour)
- **Date UTC** : `2026/11/28` | **Fenêtre horaire UTC** : `00:00` → `23:59` | **Magnitude** : `4.0` à `7.5` (ou directement `Identifiant USGS exact` → `us6000ue3p`).

### Parcours de validation dans l'interface
1. **2 · Sources & Citations** : vérifier les citations extraites, le graphique des rejets temporels UTC et les méthodes (`regex` / `ollama`).
2. **3 · Consensus & Confiance** : vérifier que le statut est `CONSENSUS_READY` (confiance ≥ **80 %** et **≥ 3** éditeurs indépendants).
3. **4 · Approbation Humaine** : se connecter avec le mot de passe `[human_approval]` et signer (`approval.json`).
4. **5 · Soumission Oracle** : effectuer le *Dry Run* puis soumettre la transaction `recordEvent` sur Hardhat (`oracle_submission_receipt.json`).
5. **6 · Indemnisation (Relief)** : vérifier que `M >= 6.5` (ex. `6.8` ou `6.7`), créer la prévisualisation, puis exécuter le versement local de `0.01 ETH` avec le mot de passe `[relief_admin]`.
6. **7 · Blockchain (Lecture)** & **8 · Expérimentations** : vérifier l'enregistrement on-chain et comparer les méthodes dans les benchmarks.

---

## 6. Dépannage rapide

- **`ModuleNotFoundError: No module named 'oracle_service'`**  
  → Toujours exécuter `set PYTHONPATH=.` dans `MultiSourceOracle\` avant de lancer un script `python scripts\...`.
- **`Relief contract unavailable: Relief deployment file missing`**  
  → Lancer `python scripts\deploy_local_relief.py` après `deploy_local_oracle.py` (avec `npx hardhat node` actif).
- **`Approval rejected: Package changed since approval`**  
  → Tu as relancé une analyse LIVE qui a mis à jour `oracle_package.json`, alors qu'un ancien `approval.json` existait déjà. Supprime l'ancien reçu :
  ```bat
  del outputs\events\EVENT_ID\approval.json
  del outputs\events\EVENT_ID\oracle_submission_receipt.json
  ```
  puis re-signe à l'étape **4 · Approbation Humaine**.
- **Vérifier les tests automatisés (optionnel)** :
  ```bat
  cd /d CHEMIN_VERS\MultiSourceOracle
  python -m pytest -q
  ```
