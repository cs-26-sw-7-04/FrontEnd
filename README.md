# FrontEnd

Run the complete local stack from this directory on Linux or WSL.

```sh
make setup
```

Setup opens [the dashboard](http://localhost:7778) in your default browser.
Run the command directly in a Linux or WSL terminal. On Linux it uses the
desktop browser. In WSL it opens the Windows browser from the current session.
If automatic launch is unavailable, open the printed URL manually.
Keep the terminal open. Ctrl+C stops the dashboard and leaves Kubernetes running.
To restart just the dashboard, use `make serve` with the auction API running on port 7777.

## Prerequisites

Install Git, GNU Make, Python 3.9+, Docker, k3d, kubectl and Helm.
Start Docker, check that Git can access the three GitHub repositories and
leave port 7778 free or running this dashboard. The local k3d cluster uses port 7777.

## What setup does

1. Clones missing repositories beside FrontEnd and pulls existing checkouts
   with fast-forward only. The branches are auction-house/main, Bidder-Simulation/main
   and sudoku-solver/master. Setup stops on an unexpected remote, wrong branch,
   tracked changes or divergent history. It never resets a checkout.
2. Runs `make cluster-create` in auction-house. This creates or reuses the
   local auction cluster and switches kubectl to k3d-auction.
3. Runs `docker login harbor.mantarias.com`. If auction/harbor-pull is missing,
   enter a pull-only Harbor username and token when prompted. Setup uses them
   for Docker login and creates the Kubernetes image pull secret after the
   namespace is deployed. Docker uses its configured credential storage.
   Existing Kubernetes credentials are preserved.
4. Runs `make deploy-up` for auction-house and `make build up` for
   Bidder-Simulation. Make builds the bidder image once. The bidder target
   restarts the bidder deployments. Sudoku needs no local build.
5. Waits for the bidder rollouts and the API health check, then runs serve.py
   or reuses the running dashboard if its page matches this checkout.

Redeploying can interrupt active experiments. In-memory tasks disappear if
the auction-house pod restarts. The dashboard uses the API key entered at
sign-in and forwards Sudoku submissions to `POST /tasks`.
