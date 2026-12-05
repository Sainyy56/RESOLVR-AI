"""SQLite-backed remediation proposals and approval decisions."""

import os
import sqlite3
from datetime import datetime, UTC
from typing import Optional, List
from .models import (
    ApprovalDecision,
    ApprovalRecord,
    RemediationResponse,
    CodeChange,
)


class ApprovalStore:
    def __init__(self, path: str = ":memory:"):
        # Each write is one atomic statement. TestClient can call the API
        # from different threads, including across consecutive requests.
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS remediation (
                request_id TEXT PRIMARY KEY,
                response TEXT NOT NULL,
                approval TEXT,
                decision TEXT
            )
        """)

    def store_response(self, request_id: str, response: RemediationResponse) -> None:
        self._db.execute("""
            INSERT INTO remediation (request_id, response) VALUES (?, ?)
            ON CONFLICT(request_id) DO UPDATE SET response = excluded.response
        """, (request_id, response.model_dump_json()))

    def get_response(self, request_id: str) -> Optional[RemediationResponse]:
        row = self._db.execute(
            "SELECT response FROM remediation WHERE request_id = ?", (request_id,)
        ).fetchone()
        return RemediationResponse.model_validate_json(row[0]) if row else None

    def record_approval(
        self,
        request_id: str,
        decision: ApprovalDecision,
        reviewer: Optional[str] = None,
        feedback: Optional[str] = None,
        approved_changes: Optional[List[str]] = None,
        rejected_changes: Optional[List[str]] = None,
        feedback_category: Optional[str] = None,
        requires_rework: bool = False,
    ) -> ApprovalRecord:
        """
        Record an approval or rejection decision.

        Args:
            request_id: ID of the remediation request
            decision: APPROVED or REJECTED
            reviewer: Who made the decision (optional)
            feedback: Feedback on the decision (optional)
            approved_changes: List of finding_ids to approve (None = all)
            rejected_changes: List of finding_ids to reject (None = all for rejections)
            feedback_category: Category of feedback
            requires_rework: Whether rework is needed

        Returns:
            The created ApprovalRecord
        """
        response = self.get_response(request_id)
        if not response:
            raise ValueError(f"No response found for request_id: {request_id}")

        # If no specific changes given, apply to all or none
        if approved_changes is None and decision == ApprovalDecision.APPROVED:
            approved_changes = [c.finding_id for c in response.changes]
        if rejected_changes is None and decision == ApprovalDecision.REJECTED:
            rejected_changes = [c.finding_id for c in response.changes]
        if approved_changes is None:
            approved_changes = []
        if rejected_changes is None:
            rejected_changes = []

        record = ApprovalRecord(
            request_id=request_id,
            decision=decision,
            reviewer=reviewer,
            feedback=feedback,
            approved_changes=approved_changes,
            rejected_changes=rejected_changes,
            timestamp=datetime.now(UTC).isoformat(),
            applied=False,
            feedback_category=feedback_category,
            requires_rework=requires_rework,
        )

        self._db.execute(
            "UPDATE remediation SET approval = ?, decision = ? WHERE request_id = ?",
            (record.model_dump_json(), record.decision.value, request_id),
        )
        return record

    def get_approval(self, request_id: str) -> Optional[ApprovalRecord]:
        """Get an approval record by request ID."""
        row = self._db.execute(
            "SELECT approval FROM remediation WHERE request_id = ?", (request_id,)
        ).fetchone()
        return ApprovalRecord.model_validate_json(row[0]) if row and row[0] else None

    def get_pending_requests(self) -> List[str]:
        return [
            rid for rid, response in self._db.execute(
                "SELECT request_id, response FROM remediation WHERE approval IS NULL"
            )
            if RemediationResponse.model_validate_json(response).requires_approval
        ]

    def _requests_with_decision(self, decision: ApprovalDecision) -> List[str]:
        return [rid for (rid,) in self._db.execute(
            "SELECT request_id FROM remediation WHERE decision = ?", (decision.value,)
        )]

    def get_approved_requests(self) -> List[str]:
        return self._requests_with_decision(ApprovalDecision.APPROVED)

    def get_rejected_requests(self) -> List[str]:
        return self._requests_with_decision(ApprovalDecision.REJECTED)

    def mark_applied(self, request_id: str) -> None:
        self._db.execute(
            """UPDATE remediation SET approval = json_set(approval, '$.applied', json('true'))
               WHERE request_id = ? AND approval IS NOT NULL""",
            (request_id,),
        )

    def get_changes_to_apply(self, request_id: str) -> List[CodeChange]:
        """
        Get the list of changes that should be applied for an approved request.

        Returns only the approved changes, not rejected ones.
        """
        record = self.get_approval(request_id)
        response = self.get_response(request_id)

        if not record or not response:
            return []

        if record.decision == ApprovalDecision.APPROVED:
            # All changes approved
            if not record.approved_changes:  # Approved all
                return response.changes
            return [c for c in response.changes if c.finding_id in record.approved_changes]

        if record.decision == ApprovalDecision.REJECTED:
            # Return only rejected changes for potential partial re-application
            if not record.rejected_changes:  # All rejected
                return []
            return []

        return []

    def clear_all(self) -> None:
        """Clear all stored approvals and responses (for testing)."""
        self._db.execute("DELETE FROM remediation")


# Global instance (singleton pattern for simplicity)
_store: Optional[ApprovalStore] = None


def get_approval_store() -> ApprovalStore:
    """Get the global approval store instance."""
    global _store
    if _store is None:
        _store = ApprovalStore(os.getenv("REMEDIATION_DB_PATH", ":memory:"))
    return _store


def reset_approval_store() -> None:
    """Reset the global approval store (for testing)."""
    global _store
    if _store is not None:
        _store._db.close()
    _store = ApprovalStore()