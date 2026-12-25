# Neo Puppet Studio

Recovered baseline from TrueNAS. Copy `.env.example` to `.env` and configure integrations locally. Run `docker compose up --build` for isolated testing on localhost:31048. Do not expose publicly: the original server has no user authentication. Character preparation requires the existing n8n workflow, not included. Production migration requires backup and verification of the existing /tmp volume.
