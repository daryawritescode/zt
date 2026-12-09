# Merge policy

Changes go through pull requests. The `main` branch requires successful
`quality` and `deployment` checks from GitHub Actions, an up-to-date branch,
and resolved review conversations. These protections apply to administrators.
Force pushes and branch deletion are prohibited.

The expected protection configuration is versioned in
`.github/branch-protection.json`. GitHub repository settings enforce it;
committing that file alone does not configure protection. A repository
administrator can apply it with the GitHub CLI from the repository root:

```sh
gh api --method PUT repos/{owner}/{repo}/branches/main/protection \
  --input .github/branch-protection.json
```

## Temporary solo-maintainer review exception

- **Rule:** Changes normally need an independent non-author approval;
  migrations, audit/history integrity and concurrency need qualified review.
- **Reason:** The repository has one maintainer, who is also its PR author.
  Independent human approval is currently unavailable.
- **Scope:** Independent approval for development changes in this repository,
  including the initial service/CLI PR. This does not waive production release
  gates, authorize production data operations, or cover cryptographic/key
  lifecycle changes.
- **Accountable owner and approver:** `daryawritescode`, the repository owner.
  Explicitly approved on December 8, 2026.
- **Compensating controls:** Pull requests, current required CI checks,
  resolved conversations, administrator enforcement, blocked force pushes and
  deletion, recorded test evidence, and maintainer inspection of the final diff.
- **Residual risk:** Author self-review can miss defects an independent reviewer
  would catch. Automated checks and agent assistance are not independent approval.
- **Review/expiry:** January 7, 2027, or when another maintainer becomes available,
  whichever comes first. Restore at least one independent approval at that point
  unless the owner explicitly records a renewed, time-bounded exception.

During this exception, the approval count is zero. Review conversation resolution
and required checks remain enforced. GitHub does not automatically expire this
configuration; the owner must restore the review requirement or record renewal
before further merges after expiry. This exception is not a production-readiness
claim and does not modify the requirements of other repositories.
