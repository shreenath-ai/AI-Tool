# Putting Writing Lab on a server

This kit installs Writing Lab on one Ubuntu server (24.04 or newer, Arm or Intel/AMD) with free HTTPS. It is written for the Oracle Cloud Always Free Arm server in the launch plan, but works on any Ubuntu server you control.

What it sets up:

- The app, the job worker and the local rewriting model, each as a system service under its own account `writinglab`, with no admin rights, a read-only system and a memory limit.
- Caddy in front, which gets and renews a free Let's Encrypt certificate and adds HSTS. Caddy writes no access log.
- Settings in `/etc/writinglab/writinglab.env`: your host name only, secure cookies on, web search off.
- Data in `/var/lib/writinglab`, readable only by the service account.

The app refuses to start if it is allowed to serve a real host name without secure cookies.

## What you need first

1. **A host name.** HTTPS needs a name, not just an IP address. Free option: a DuckDNS subdomain (for example `mylab.duckdns.org`) pointed at the server's public IP. A domain you already own also works.
2. **The server.** In Oracle Cloud: create a Compute instance, shape *VM.Standard.A1.Flex* (Ampere), 2 OCPU and 12 GB memory, image *Canonical Ubuntu 24.04*, and add your SSH public key. Keep pay-as-you-go off.
3. **Open ports 80 and 443 in Oracle.** In the instance's subnet, open *Security List* and add two ingress rules: source `0.0.0.0/0`, TCP, destination ports `80` and `443`. The install script opens the same ports in the server's own firewall.

Do not put passwords, card numbers or keys in chat or in this repository.

## Install

Connect with SSH, then:

```bash
sudo apt-get update && sudo apt-get install -y git
git clone -b eval/pilot-fixtures https://github.com/shreenath-ai/AI-Tool.git writinglab
sudo WRITINGLAB_DOMAIN=mylab.duckdns.org bash writinglab/deploy/linux/install.sh
```

It takes about 15–30 minutes. Most of that time goes to building llama.cpp and downloading the 1 GB model. Run the same command again later to update; your data is kept.

If the repository is private, make a bundle on your PC and copy it over instead of cloning:

```powershell
git bundle create writinglab.bundle eval/pilot-fixtures
scp writinglab.bundle ubuntu@<server-ip>:
```

```bash
git clone -b eval/pilot-fixtures writinglab.bundle writinglab
sudo WRITINGLAB_DOMAIN=mylab.duckdns.org WRITINGLAB_REPO=$HOME/writinglab.bundle bash writinglab/deploy/linux/install.sh
```

## Check it

```bash
bash writinglab/deploy/linux/check.sh mylab.duckdns.org
```

Every line should start with `ok`.

## Create the owner account

For safety, the owner account can only be created from the server itself. From your PC, open an SSH tunnel:

```powershell
ssh -L 8765:127.0.0.1:8765 ubuntu@<server-ip>
```

While it is open, go to http://127.0.0.1:8765 in your browser and create the owner account. Then sign in at `https://<your host name>` and create invitations from **Activity & exports**.

## Not done by this kit

- **AI detector.** The current detector was trained on text whose rights are not cleared, so it stays on your PC. Until a detector trained on permitted text is copied to `/opt/writinglab/models/detector`, the site shows "Not trained yet" for that check.
- **Web search** stays off until the provider terms are reviewed (`docs/PILOT-PRIVACY.md`). To turn it on later, add `TAVILY_API_KEY=...` to `/etc/writinglab/writinglab.env` and run `sudo systemctl restart writinglab-worker writinglab-web`.
- **Off-server backups.** Daily backups stay on the same server, so they don't protect against losing it.
- **Capacity.** The model handles one revision at a time. How many students one server can serve has not been measured.

## Useful commands

```bash
sudo systemctl status writinglab-web writinglab-worker writinglab-model caddy
sudo journalctl -u writinglab-worker --since "1 hour ago"
sudo systemctl restart writinglab-web writinglab-worker
```
