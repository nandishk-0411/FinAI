"""Case memory (RAG) for Agent 3. Only masked text is stored; searches are always scoped to one
`business_key` in the SQL itself, so two businesses can never see each other's visits."""

import json
import uuid
from datetime import UTC, datetime

from finai.agent1.shield import mask
from finai.db import Database
from finai.vectors import cosine, embed

_NO_DIGITS = str.maketrans("0123456789", "ghijklmnop")


class CaseMemory:
    def __init__(self, db: Database, presidio: bool = False):
        self.db, self.presidio = db, presidio

    def add(
        self,
        business_key: str,
        application_id: str | None,
        visit_label: str,
        source_type: str,
        text: str,
    ) -> str:
        clean = mask(text, strict=True, presidio=self.presidio).text  # raises if unmaskable
        # Digit-free ids: a long digit run inside a hex id looks like a phone number to the gate.
        cid = uuid.uuid4().hex.translate(_NO_DIGITS)
        vec = json.dumps([round(x, 6) for x in embed(clean)])
        self.db.run(
            "INSERT INTO case_memory_chunks(id,business_key,application_id,visit_label,"
            "source_type,sanitized_content,embedding,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                cid,
                business_key,
                application_id,
                visit_label,
                source_type,
                clean,
                vec,
                datetime.now(UTC).isoformat(),
            ),
        )
        return cid

    def search(self, business_key: str, query: str, k: int = 5) -> list[dict]:
        rows = self.db.run(
            f"SELECT id, visit_label, source_type, sanitized_content, created_at, {self.db.emb_expr}"
            " FROM case_memory_chunks WHERE business_key=?",
            (business_key,),
        )
        q = embed(mask(query, strict=True).text)
        scored = sorted(
            ((cosine(q, json.loads(r["embedding"])), r) for r in rows), key=lambda x: -x[0]
        )[: max(1, min(k, 20))]
        return [
            {
                "id": r["id"],
                "visit_label": r["visit_label"],
                "source_type": r["source_type"],
                "text": r["sanitized_content"],
                "score": round(s, 4),
            }
            for s, r in scored
        ]

    def all_for(self, business_key: str) -> list[dict]:
        rows = self.db.run(
            "SELECT id, visit_label, source_type, sanitized_content FROM case_memory_chunks "
            "WHERE business_key=? ORDER BY visit_label, created_at",
            (business_key,),
        )
        return [
            {
                "id": r["id"],
                "visit_label": r["visit_label"],
                "source_type": r["source_type"],
                "text": r["sanitized_content"],
            }
            for r in rows
        ]
