"""Read-only view of the local Hardhat contracts, without signing or sending transactions."""
from pathlib import Path
import json
import streamlit as st


def render_blockchain(package: dict, project_root: Path) -> None:
    from oracle_service.evidence import evidence_hash
    from oracle_service.validate import validate_oracle_package

    st.subheader("Oracle et Blockchain — lecture seule")
    ok, reason, candidate = validate_oracle_package(package)
    st.write("**Éligible à la revue humaine :**", "Oui" if ok else "Non")
    st.write("**Justification :**", reason)
    st.code(evidence_hash(package), language="text")
    st.caption("Empreinte Keccak-256 du paquet chargé. Elle identifie le contenu, mais ne remplace pas une approbation signée.")
    if candidate:
        st.json(candidate)
    else:
        st.warning("Aucune soumission proposée. L'analyse doit respecter les règles de consensus et être approuvée.")

    st.divider()
    st.write("**Lecture de l'Oracle Hardhat local**")
    rpc = st.text_input("URL RPC locale", "http://127.0.0.1:8545", key="rpc_url")
    address = st.text_input("Adresse EarthquakeOracle", value="0x5fbdb2315678afecb367f032d93f642f64180aa3", key="oracle_contract_address")
    st.caption("Adresse préremplie issue de ton déploiement de démonstration ; vérifie-la après tout redémarrage de Hardhat.")
    if st.button("Lire le contrat (aucune transaction)"):
        try:
            from web3 import Web3
            w3 = Web3(Web3.HTTPProvider(rpc, request_kwargs={"timeout": 5}))
            if not w3.is_connected():
                raise RuntimeError("RPC indisponible")
            if w3.eth.chain_id != 31337:
                raise RuntimeError("Seul le réseau de test Hardhat 31337 est autorisé")
            if not w3.is_address(address):
                raise RuntimeError("Adresse non valide")
            address = w3.to_checksum_address(address)
            if not w3.eth.get_code(address):
                raise RuntimeError("Aucun contrat déployé à cette adresse")
            artifacts = list((project_root / "blockchain" / "artifacts").rglob("EarthquakeOracle.json"))
            artifacts = [p for p in artifacts if p.parent.name == "EarthquakeOracle.sol"]
            if len(artifacts) != 1:
                raise RuntimeError("ABI introuvable : exécuter npx hardhat compile")
            abi = json.loads(artifacts[0].read_text(encoding="utf-8"))["abi"]
            contract = w3.eth.contract(address=address, abi=abi)
            event_id = (package.get("usgs_reference") or {}).get("event_id")
            if not event_id:
                raise RuntimeError("Identifiant USGS manquant")
            record = contract.functions.getEvent(event_id).call()
            st.success("Connexion à Hardhat établie.")
            st.write("**Réseau :**", w3.eth.chain_id)
            st.write("**Événement enregistré :**", bool(record[5]))
            if record[5]:
                st.json({"magnitude_x10": int(record[0]), "confidence_bps": int(record[1]),
                         "publishers": int(record[2]), "evidence_hash": Web3.to_hex(record[3]),
                         "recorded_at": int(record[4])})
            else:
                st.info("Cet événement réel n'est pas enregistré dans l'Oracle local.")
        except Exception as exc:
            st.error(f"Impossible de lire la Blockchain locale : {exc}")
    st.info("Les paiements et soumissions ne sont pas accessibles depuis cette première interface. La passerelle signée sera intégrée après son test de bout en bout.")
