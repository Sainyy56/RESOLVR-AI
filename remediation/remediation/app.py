"""
FastAPI application for the Remediation module.

Provides endpoints for generating and applying code fixes
for accessibility issues.
"""

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pathlib import Path
import uuid
import logging
import html.parser
from typing import Optional

from remediation.models import (
    AccessibilityFinding,
    RemediationRequest,
    RemediationResponse,
    IssueType,
    ChangeType,
    CodeChange,
    ApprovalDecision,
    ApprovalRecord,
    RemediationStatus,
    ApprovalRequest,
    RejectionRequest,
    ApplyRequest,
    ApplyResponse,
    VerifyRequest,
    VerificationReport,
    VerificationStatus,
)
from remediation.button_fixer import (
    generate_button_fix as _generate_button_fix_impl,
    generate_unified_diff as _button_unified_diff,
)
from remediation.input_fixer import (
    generate_input_fix as _generate_input_fix_impl,
    generate_unified_diff as _input_unified_diff,
)
from remediation.approval_store import get_approval_store
from remediation.image_fixer import (
    generate_image_fix as _generate_image_fix_impl,
    generate_unified_diff as _image_unified_diff,
)
from remediation.link_fixer import (
    generate_link_fix as _generate_link_fix_impl,
    generate_unified_diff as _link_unified_diff,
)
from remediation.generic_fixer import (
    generate_heading_fix as _generate_heading_fix_impl,
    generate_contrast_fix as _generate_contrast_fix_impl,
    generate_unified_diff as _generic_unified_diff,
)
from remediation.patch_applier import apply_patches_in_isolation, generate_patch_summary
from remediation.verification_service import create_verification_service

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="RESOLVR-AI - Remediation Service",
    description="Generate and apply code fixes for accessibility issues",
    version="0.1.0",
)


@app.get("/health", include_in_schema=False)
async def health():
    get_approval_store()
    return {"status": "healthy"}


class ValidationError(Exception):
    """Custom exception for validation errors."""
    def __init__(self, message: str, field: Optional[str] = None):
        self.message = message
        self.field = field
        super().__init__(self.message)


@app.exception_handler(ValidationError)
async def validation_exception_handler(request: Request, exc: ValidationError):
    """Handle validation errors with a consistent response format."""
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "error": "validation_failed",
            "message": exc.message,
            "field": exc.field,
        }
    )


def validate_finding(finding: AccessibilityFinding, index: int) -> None:
    """
    Validate a single accessibility finding.

    Raises ValidationError if validation fails.
    """
    # Validate finding_id
    if not finding.finding_id or len(finding.finding_id) > 100:
        raise ValidationError(
            f"Finding ID must be 1-100 characters",
            field=f"findings[{index}].finding_id"
        )

    # Validate element selector
    if not finding.element or len(finding.element) > 500:
        raise ValidationError(
            "Element selector is required and must be <= 500 characters",
            field=f"findings[{index}].element"
        )

    # Validate HTML content
    if not finding.html or len(finding.html) > 50000:
        raise ValidationError(
            "HTML content is required and must be <= 50000 characters",
            field=f"findings[{index}].html"
        )

    # Validate file_path if provided
    if finding.file_path:
        validate_file_path(finding.file_path, index)

    # Validate line_number if provided
    if finding.line_number is not None and finding.line_number < 1:
        raise ValidationError(
            "Line number must be positive",
            field=f"findings[{index}].line_number"
        )


def validate_file_path(file_path: str, finding_index: int) -> None:
    """
    Validate that a file path is safe and reasonable.

    Prevents path traversal attacks and validates format.
    """
    if not file_path:
        return

    # Check for path traversal attempts
    if ".." in file_path:
        raise ValidationError(
            "File path cannot contain '..' (path traversal)",
            field=f"findings[{finding_index}].file_path"
        )

    # Check for absolute paths starting with /
    if file_path.startswith("/") and not file_path.startswith("/project/") and not file_path.startswith("/home/"):
        # Allow absolute paths for now, but log for security
        logger.warning(f"Unusual absolute path in finding: {file_path}")

    # Validate path format
    try:
        Path(file_path)  # This will raise if invalid format
    except Exception as e:
        raise ValidationError(
            f"Invalid file path format: {str(e)}",
            field=f"findings[{finding_index}].file_path"
        )

    # Check path length
    if len(file_path) > 1000:
        raise ValidationError(
            "File path must be <= 1000 characters",
            field=f"findings[{finding_index}].file_path"
        )


def validate_html_safety(html: str, finding_index: int) -> None:
    """
    Perform basic HTML safety validation.

    This is a lightweight check - more thorough validation
    will happen during actual analysis.
    """
    # Check for obviously dangerous patterns (basic check)
    dangerous_patterns = [
        "javascript:",
        "vbscript:",
        "onerror=",
        "onclick=",
    ]

    html_lower = html.lower()
    for pattern in dangerous_patterns:
        if pattern in html_lower:
            logger.warning(
                f"Potentially dangerous HTML pattern found in finding {finding_index}: {pattern}"
            )
            # Don't raise error - just log warning


def validate_request(request: RemediationRequest) -> None:
    """
    Validate the entire remediation request.

    Raises ValidationError if validation fails.
    """
    # Check findings array is not empty
    if not request.findings:
        raise ValidationError(
            "At least one finding is required"
        )

    # Limit number of findings per request (prevent abuse)
    if len(request.findings) > 100:
        raise ValidationError(
            "Maximum 100 findings per request"
        )

    # Validate each finding
    for idx, finding in enumerate(request.findings):
        validate_finding(finding, idx)
        validate_html_safety(finding.html, idx)

    # Validate repo_path if provided
    if request.repo_path:
        if len(request.repo_path) > 500:
            raise ValidationError(
                "Repository path must be <= 500 characters"
            )
        if ".." in request.repo_path:
            raise ValidationError(
                "Repository path cannot contain '..' (path traversal)"
            )

    # Validate target_branch if provided
    if request.target_branch:
        if not request.target_branch.replace("-", "").replace("_", "").isalnum():
            raise ValidationError(
                "Branch name can only contain alphanumeric characters, hyphens, and underscores"
            )
        if len(request.target_branch) > 100:
            raise ValidationError(
                "Branch name must be <= 100 characters"
            )


@app.post("/remediate", response_model=RemediationResponse)
async def remediate(request: RemediationRequest) -> RemediationResponse:
    """
    Generate code fixes for accessibility findings.

    This endpoint receives findings from the AI Investigator,
    validates the input, generates appropriate code changes,
    and returns proposed fixes for developer approval.

    Args:
        request: RemediationRequest containing findings to fix

    Returns:
        RemediationResponse with proposed code changes

    Raises:
        400 Bad Request: If input validation fails
    """
    # Validate the request
    validate_request(request)

    logger.info(f"Processing remediation request with {len(request.findings)} findings")

    request_id = str(uuid.uuid4())

    changes = []

    for finding in request.findings:
        # Map issue types to their fix generators
        fix = generate_fix_for_finding(finding)
        if fix:
            changes.append(fix)

    summary = f"{len(changes)} change(s) proposed: "
    if changes:
        change_types = [c.change_type.value for c in changes]
        summary += ", ".join(change_types)
    else:
        summary += "No automatic fixes generated"

    logger.info(f"Generated {len(changes)} changes for request {request_id}")

    response = RemediationResponse(
        request_id=request_id,
        changes=changes,
        status="pending",
        requires_approval=len(changes) > 0,
        summary=summary,
    )

    # Store the response for later approval
    store = get_approval_store()
    store.store_response(request_id, response)

    return response


def generate_fix_for_finding(finding: AccessibilityFinding):
    """
    Generate a code fix for a single accessibility finding.

    Dispatches to the appropriate fixer based on issue type.
    """
    issue = finding.issue_type.value

    if issue == IssueType.BUTTON_NAME_MISSING.value:
        return _generate_button_name_fix(finding)
    if issue == IssueType.INPUT_LABEL_MISSING.value:
        return _generate_input_label_fix(finding)
    if issue == IssueType.IMAGE_ALT_MISSING.value:
        return _generate_image_alt_fix(finding)
    if issue == IssueType.LINK_NAME_MISSING.value:
        return _generate_link_name_fix(finding)
    if issue == IssueType.FORM_INPUT_EMPTY.value:
        return _generate_form_input_empty_fix(finding)
    if issue == IssueType.HEADING_IMPROPER.value:
        return _generate_heading_fix(finding)
    if issue == IssueType.CONTRAST_INSUFFICIENT.value:
        return _generate_contrast_fix(finding)

    return None


def _build_code_change(
    finding: AccessibilityFinding,
    fix,
    diff_func,
    change_type: ChangeType,
    explanation_attr: str = "explanation",
):
    """Build a CodeChange from a fixer result if it represents a real change."""
    original = getattr(fix, "original_html", finding.html)
    fixed = getattr(fix, "fixed_html", original)
    if fixed == original:
        return None

    diff = diff_func(original, fixed, file_path=finding.file_path or "index.html")
    explanation = getattr(fix, explanation_attr, None) or "Applied accessibility remediation"
    return CodeChange(
        finding_id=finding.finding_id,
        file_path=finding.file_path or "unknown",
        original_code=original,
        modified_code=fixed,
        diff=diff.rstrip("\n"),
        change_type=change_type,
        explanation=explanation,
    )


def _generate_button_name_fix(finding: AccessibilityFinding):
    """Generate a fix for missing button accessible name."""
    fix = _generate_button_fix_impl(finding.html)
    return _build_code_change(
        finding,
        fix,
        _button_unified_diff,
        ChangeType.ADD_ARIA_LABEL,
    )


def _generate_input_label_fix(finding: AccessibilityFinding):
    """Generate a fix for missing input label."""
    fix = _generate_input_fix_impl(finding.html)
    return _build_code_change(
        finding,
        fix,
        _input_unified_diff,
        ChangeType.ADD_ARIA_LABEL,
    )


def _generate_image_alt_fix(finding: AccessibilityFinding):
    """Generate a fix for missing image alt text."""
    fix = _generate_image_fix_impl(finding.html)
    change_type = getattr(fix, "change_type", ChangeType.ADD_ALT_ATTRIBUTE)
    return _build_code_change(
        finding,
        fix,
        _image_unified_diff,
        change_type,
    )


def _generate_link_name_fix(finding: AccessibilityFinding):
    """Generate a fix for missing link accessible name."""
    fix = _generate_link_fix_impl(finding.html)
    change_type = getattr(fix, "change_type", ChangeType.ADD_ACCESSIBLE_NAME)
    return _build_code_change(
        finding,
        fix,
        _link_unified_diff,
        change_type,
    )


def _generate_form_input_empty_fix(finding: AccessibilityFinding):
    """Generate a fix for empty/unlabeled form inputs.

    Falls back to input label remediation which is a safe default for
    form controls missing accessible naming/value context.
    """
    fix = _generate_input_fix_impl(finding.html)
    change = _build_code_change(
        finding,
        fix,
        _input_unified_diff,
        ChangeType.ADD_ARIA_LABEL,
    )
    if change:
        return change

    # If no direct input/select/textarea fix was possible, try button-like controls
    return _generate_button_name_fix(finding)


def _generate_heading_fix(finding: AccessibilityFinding):
    """Generate a fix for improper heading structure."""
    fix = _generate_heading_fix_impl(finding.html, finding.context, finding.suggested_fix)
    if not fix:
        return None
    change_type = getattr(fix, "change_type", ChangeType.FIX_HEADING_LEVEL)
    return _build_code_change(
        finding,
        fix,
        _generic_unified_diff,
        change_type,
    )


def _generate_contrast_fix(finding: AccessibilityFinding):
    """Generate a fix for insufficient color contrast."""
    fix = _generate_contrast_fix_impl(finding.html, finding.context, finding.suggested_fix)
    if not fix:
        return None
    change_type = getattr(fix, "change_type", ChangeType.ADD_CONTRAST_STYLES)
    return _build_code_change(
        finding,
        fix,
        _generic_unified_diff,
        change_type,
    )


# ============================================================================
# Approval Endpoints - Milestone 6 Phase 1
# ============================================================================

@app.post("/approve/{request_id}", response_model=ApprovalRecord)
async def approve_request(
    request_id: str,
    approval: ApprovalRequest
):
    """
    Approve a remediation request.

    Approves the proposed changes for application. Can optionally
    approve only specific changes by providing their finding_ids.

    Args:
        request_id: ID of the remediation request to approve
        approval: ApprovalRequest with reviewer, feedback, and optional approved_changes

    Returns:
        ApprovalRecord with the decision details

    Raises:
        404 Not Found: If request_id doesn't exist
        400 Bad Request: If no changes to approve
    """
    store = get_approval_store()

    # Check if response exists
    response = store.get_response(request_id)
    if not response:
        raise HTTPException(
            status_code=404,
            detail=f"Remediation request {request_id} not found"
        )

    # Check if already approved
    existing = store.get_approval(request_id)
    if existing and existing.decision == ApprovalDecision.APPROVED:
        raise HTTPException(
            status_code=400,
            detail=f"Request {request_id} has already been approved"
        )

    # Record the approval
    record = store.record_approval(
        request_id=request_id,
        decision=ApprovalDecision.APPROVED,
        reviewer=approval.reviewer,
        feedback=approval.feedback,
        approved_changes=approval.approved_changes,
    )

    logger.info(f"Approved remediation request {request_id} by {approval.reviewer or 'anonymous'}")

    return record


@app.post("/reject/{request_id}", response_model=ApprovalRecord)
async def reject_request(
    request_id: str,
    rejection: RejectionRequest
):
    """
    Reject a remediation request.

    Rejects the proposed changes. Can optionally reject only specific
    changes by providing their finding_ids (useful for partial rejection).

    Args:
        request_id: ID of the remediation request to reject
        rejection: RejectionRequest with reviewer, feedback, and optional rejected_changes

    Returns:
        ApprovalRecord with the decision details

    Raises:
        404 Not Found: If request_id doesn't exist
    """
    store = get_approval_store()

    # Check if response exists
    response = store.get_response(request_id)
    if not response:
        raise HTTPException(
            status_code=404,
            detail=f"Remediation request {request_id} not found"
        )

    # Record the rejection
    record = store.record_approval(
        request_id=request_id,
        decision=ApprovalDecision.REJECTED,
        reviewer=rejection.reviewer,
        feedback=rejection.feedback,
        rejected_changes=rejection.rejected_changes,
        feedback_category=rejection.feedback_category,
        requires_rework=rejection.requires_rework,
    )

    logger.info(f"Rejected remediation request {request_id} by {rejection.reviewer or 'anonymous'}")

    return record


@app.get("/status/{request_id}", response_model=RemediationStatus)
async def get_request_status(request_id: str):
    """
    Get the current status of a remediation request.

    Shows whether the request is pending, approved, rejected, or applied.

    Args:
        request_id: ID of the remediation request

    Returns:
        RemediationStatus with current state

    Raises:
        404 Not Found: If request_id doesn't exist
    """
    store = get_approval_store()

    response = store.get_response(request_id)
    if not response:
        raise HTTPException(
            status_code=404,
            detail=f"Remediation request {request_id} not found"
        )

    approval = store.get_approval(request_id)

    # Determine status
    if approval:
        status = approval.decision.value
        if approval.applied and approval.decision != ApprovalDecision.REJECTED:
            status = "applied"
    else:
        status = "pending" if response.requires_approval else response.status

    return RemediationStatus(
        request_id=request_id,
        status=status,
        approval_status=approval.decision if approval else ApprovalDecision.PENDING,
        changes=response.changes,
        approval_record=approval,
        summary=response.summary,
    )


@app.get("/pending", response_model=list[str])
async def list_pending_requests():
    """
    List all remediation requests pending approval.

    Returns:
        List of request IDs awaiting approval
    """
    store = get_approval_store()
    return store.get_pending_requests()


@app.post("/apply/{request_id}", response_model=ApplyResponse)
async def apply_request(request_id: str, apply_request: Optional[ApplyRequest] = None):
    """
    Apply approved remediation changes in a safe isolated environment.

    Uses the approval store to determine which changes are approved for the
    given request, applies them via the patch applier, and marks the request
    as applied when successful (unless dry_run is true).

    Args:
        request_id: ID of the remediation request
        apply_request: Optional apply options (repo_path, dry_run)

    Returns:
        ApplyResponse with per-change results and summary

    Raises:
        404 Not Found: If request_id doesn't exist
        400 Bad Request: If request is not approved or has no changes to apply
    """
    store = get_approval_store()

    response = store.get_response(request_id)
    if not response:
        raise HTTPException(
            status_code=404,
            detail=f"Remediation request {request_id} not found"
        )

    approval = store.get_approval(request_id)
    if not approval or approval.decision != ApprovalDecision.APPROVED:
        raise HTTPException(
            status_code=400,
            detail=f"Request {request_id} must be approved before applying changes"
        )

    changes = store.get_changes_to_apply(request_id)
    if not changes:
        raise HTTPException(
            status_code=400,
            detail=f"No approved changes to apply for request {request_id}"
        )

    options = apply_request or ApplyRequest()
    success, results = apply_patches_in_isolation(changes, repo_path=options.repo_path)

    summary = generate_patch_summary(changes)
    if options.dry_run:
        summary = f"[DRY RUN] {summary}"
    elif success:
        store.mark_applied(request_id)

    # Refresh approval record after potential update
    approval = store.get_approval(request_id)

    serialized_results = [
        {
            "success": r.success,
            "file_path": r.file_path,
            "original_hash": r.original_hash,
            "modified_hash": r.modified_hash,
            "changes_applied": r.changes_applied,
            "backup_path": r.backup_path,
            "error_message": r.error_message,
        }
        for r in results
    ]

    return ApplyResponse(
        request_id=request_id,
        applied=bool(approval and approval.applied),
        dry_run=options.dry_run,
        success=success,
        summary=summary,
        results=serialized_results,
        approval_record=approval,
    )


# ============================================================================
# Verification Endpoints
# ============================================================================

# Create verification service instance
_verification_service = create_verification_service()


@app.post("/verify/{request_id}", response_model=VerificationReport)
async def verify_request(request_id: str, verify_request: VerifyRequest = None):
    """
    Run build and test verification for an applied remediation request.
    
    Verifies that applied patches don't break the project by running
    configured build and test commands in a safe, isolated manner.
    
    Args:
        request_id: ID of the remediation request
        verify_request: Optional verification options (repo_path, run_build, run_tests)
        
    Returns:
        VerificationReport with build and test results
        
    Raises:
        404 Not Found: If request_id doesn't exist
        400 Bad Request: If request is not applied or repo_path is missing
    """
    store = get_approval_store()
    
    response = store.get_response(request_id)
    if not response:
        raise HTTPException(
            status_code=404,
            detail=f"Remediation request {request_id} not found"
        )
    
    approval = store.get_approval(request_id)
    if not approval or approval.decision != ApprovalDecision.APPROVED:
        raise HTTPException(
            status_code=400,
            detail=f"Request {request_id} must be approved before verification"
        )
    
    if not approval.applied:
        raise HTTPException(
            status_code=400,
            detail=f"Request {request_id} must be applied before verification"
        )
    
    # Determine repo_path
    options = verify_request or VerifyRequest()
    repo_path = options.repo_path
    
    if not repo_path:
        # Try to get repo_path from original request
        # For now, require explicit repo_path
        raise HTTPException(
            status_code=400,
            detail="repo_path is required for verification"
        )
    
    # Validate repo_path
    if ".." in repo_path:
        raise HTTPException(
            status_code=400,
            detail="Repository path cannot contain '..' (path traversal)"
        )
    
    logger.info(f"Running verification for request {request_id} on {repo_path}")
    
    # Run verification
    report = _verification_service.verify(
        request_id=request_id,
        repo_path=repo_path,
        run_build=options.run_build,
        run_tests=options.run_tests,
    )
    
    logger.info(f"Verification completed for {request_id}: {report.overall_status}")
    
    return report