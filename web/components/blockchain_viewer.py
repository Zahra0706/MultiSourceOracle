"""Read-only view of the local Hardhat contracts, without signing or sending transactions."""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from web.i18n import get_lang


def render_blockchain(package: dict, project_root: Path) -> None:
    from oracle_service.evidence import evidence_hash
    from oracle_service.validate import validate_oracle_package

    lang = get_lang()
    st.subheader(
        "Oracle et Blockchain — lecture seule"
        if lang == "fr"
        else "Oracle & Blockchain — Read-Only"
    )
    st.caption(
        "Lecture seule : cette interface ne signe aucune approbation et ne soumet aucune transaction."
        if lang == "fr"
        else "Read-only: this view does not sign approvals or submit transactions."
    )

    ok, reason, candidate = validate_oracle_package(package)
    st.write(
        "**Éligible à la revue humaine :**" if lang == "fr" else "**Eligible for human review:**",
        ("Oui" if lang == "fr" else "Yes") if ok else ("Non" if lang == "fr" else "No"),
    )
    st.write("**Justification :**" if lang == "fr" else "**Reason:**", reason)
    st.code(evidence_hash(package), language="text")
    st.caption(
        "Empreinte Keccak-256 du paquet chargé."
        if lang == "fr"
        else "Keccak-256 digest of the loaded package."
    )
    if candidate:
        st.json(candidate)
    else:
        st.warning(
            "Aucune soumission proposée. L'analyse doit respecter les règles de consensus."
            if lang == "fr"
            else "No submission proposed. Analysis must satisfy consensus rules."
        )

    st.divider()
    st.write(
        "**Lecture de l'Oracle Hardhat local**"
        if lang == "fr"
        else "**Read local Hardhat Oracle**"
    )
    rpc = st.text_input("URL RPC" if lang == "fr" else "RPC URL", "http://127.0.0.1:8545", key="rpc_url")
    address = st.text_input(
        "Adresse EarthquakeOracle" if lang == "fr" else "EarthquakeOracle Address",
        value="0x5fbdb2315678afecb367f032d93f642f64180aa3",
        key="oracle_contract_address",
    )
    if st.button("Lire le contrat (aucune transaction)" if lang == "fr" else "Read contract (no transaction)"):
        try:
            from web3 import Web3

            w3 = Web3(Web3.HTTPProvider(rpc, request_kwargs={"timeout": 5}))
            if not w3.is_connected():
                raise RuntimeError("RPC indisponible" if lang == "fr" else "RPC unavailable")
            if w3.eth.chain_id != 31337:
                raise RuntimeError("Seul le réseau Hardhat 31337 est autorisé" if lang == "fr" else "Only Hardhat chain 31337 is allowed")
            if not w3.is_address(address):
                raise RuntimeError("Adresse non valide" if lang == "fr" else "Invalid address")
            address = w3.to_checksum_address(address)
            if not w3.eth.get_code(address):
                raise RuntimeError("Aucun contrat déployé à cette adresse" if lang == "fr" else "No contract deployed at this address")
            artifacts = list((project_root / "blockchain" / "artifacts").rglob("EarthquakeOracle.json"))
            artifacts = [p for p in artifacts if p.parent.name == "EarthquakeOracle.sol"]
            if len(artifacts) != 1:
                raise RuntimeError("ABI introuvable : exécuter npx hardhat compile")
            abi = json.loads(artifacts[0].read_text(encoding="utf-8"))["abi"]
            contract = w3.eth.contract(address=address, abi=abi)
            event_id = (package.get("usgs_reference") or {}).get("event_id")
            if not event_id:
                raise RuntimeError("Identifiant USGS manquant" if lang == "fr" else "Missing USGS event ID")
            record = contract.functions.getEvent(event_id).call()
            st.success("Connexion à Hardhat établie." if lang == "fr" else "Connected to Hardhat.")
            st.write("**Chain ID :**", w3.eth.chain_id)
            st.write(
                "**Événement enregistré :**" if lang == "fr" else "**Event recorded:**",
                bool(record[5]),
            )
            if record[5]:
                st.json(
                    {
                        "magnitude_x10": int(record[0]),
                        "confidence_bps": int(record[1]),
                        "publishers": int(record[2]),
                        "evidence_hash": Web3.to_hex(record[3]),
                        "recorded_at": int(record[4]),
                    }
                )
            else:
                st.info(
                    "Cet événement n'est pas encore enregistré dans l'Oracle local."
                    if lang == "fr"
                    else "This event is not recorded on the local Oracle yet."
                )
        except Exception as exc:
            st.error(f"Error: {exc}")
