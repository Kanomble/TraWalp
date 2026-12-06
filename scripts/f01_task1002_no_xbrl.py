"""Evidence contract for a filing with no structured XBRL in its bound originals."""

import f01_task1001_pipeline as pipeline

STATUS = "NO_STRUCTURED_XBRL_IN_BOUND_ORIGINALS"
CONTRACT = "F01_NO_STRUCTURED_XBRL_V1"
STRUCTURED_SUFFIXES = (".xml", ".xsd", ".xbrl", ".zip")


def html_only(evidence):
    return (
        bool(evidence["documents"])
        and not any(name.lower().endswith(STRUCTURED_SUFFIXES) for name in evidence["listed"])
        and all(
            doc["type"] == "HTML" and not (doc["schema_refs"] or doc["inline_markers"])
            for doc in evidence["documents"]
        )
    )


def prior_binding(binding):
    return {key: value for key, value in binding.items() if key != "no_structured_xbrl"} | {
        "reason": "LOCAL_DTS_INCOMPLETE"
    }


def valid_binding(binding, policy, metadata, token):
    evidence = binding.get("no_structured_xbrl") or {}
    if evidence.get("contract") != CONTRACT:
        return False
    receipt = binding["receipt"]
    return (
        binding["reason"] == STATUS
        and binding["gaps"] == []
        and not binding.get("sha256")
        and bool(binding.get("dts_sha256"))
        and binding["original_sha256"] == pipeline.fingerprint(receipt)
        and evidence["prior_checkpoint"]
        == pipeline.fingerprint([policy, metadata, prior_binding(binding)])
        and {doc["filename"]: doc["sha256"] for doc in receipt["documents"]}
        == {"index.json": evidence["index_sha256"]}
        | {doc["filename"]: doc["sha256"] for doc in evidence["documents"]}
        and html_only(evidence)
        and token == pipeline.fingerprint([policy, metadata, binding])
    )
