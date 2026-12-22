# M2 cross-view verification

See the [walkthrough](../../../../docs/experiments/m2-walkthrough/README.md)
for setup, exact commands, evidence boundaries and M3 interface requirements.
Tests exercise the registered real UI and local API. Production and DEV projects
are explicit; the lab never silently substitutes a mock production application.
No dependency or application changes are needed. Browser network routes permit
only the project's exact loopback origin. Cross-view attachments log requests.
Additional domain-specific failure matrices remain in the component suites
linked by the walkthrough rather than being claimed as field observations.
