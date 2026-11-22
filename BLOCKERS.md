# Blockers

Things that could not be finished or need a human. Newest last.

## B1 Vercel will not auto-deploy the teammate's commits (22 Nov 2026)

**Status:** open, needs a decision by the team. Does not block the backend.

Vercel's Hobby plan does not support collaboration on private repositories: the commit author must be
the owner of the Vercel account that holds the project
([Vercel docs](https://vercel.com/docs/deployments/troubleshoot-project-collaboration)). Frontend
commits pushed by anyone else will show a blocked deployment.

Options, all for the account owner:

1. Run `python scripts/deploy_vercel.py deploy` from `backend/` after the teammate pushes. Free.
2. Move the Vercel project to the account of whoever writes the frontend.
3. Upgrade to Vercel Pro and add the teammate. Paid.
4. Make the repository public. This was not done, because visibility is the owners' decision.
