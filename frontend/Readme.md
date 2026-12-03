# Audit dashboard

Open `http://127.0.0.1:8080/dashboard/` after starting the backend. The
dashboard submits an approved URL, polls job status, and displays Investigator
findings. For eligible findings it can request proposals and record approval
or rejection through the Remediation service. Review decisions are kept by
that service in memory. Applying or rescanning a patch is a separate step.
See the [backend setup](../backend/Readme.md).
