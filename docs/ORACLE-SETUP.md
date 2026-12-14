# Setting up the free Oracle server (founder steps)

Decided 14 December 2026. You do these steps yourself: Claude never creates accounts or types passwords or card numbers. About 30–60 minutes.

## 1. Sign up

1. Go to oracle.com/cloud/free and choose **Start for free**.
2. Use a project email if you have one. Oracle asks for a card to check your identity. It does not charge it on the free tier.
3. **Home region: UK South (London)** (decided 14 December; most students study abroad). You cannot change it later. If London has no free server, try Frankfurt or Amsterdam. Billing country and card must match: the founder lives in Germany, so use the German card with Billing Country Germany. The billing country does not change the server region.
4. Never click **Upgrade to Pay As You Go**. Our rule is free only.

## 2. Create the server

In the Oracle console: **Compute → Instances → Create instance**.

- Image: **Canonical Ubuntu 24.04**.
- Shape: **Ampere → VM.Standard.A1.Flex**, **2 OCPU**, **12 GB** memory.
- SSH key: choose **Generate a key pair** and download both files. Keep the private key safe on your PC (never in chat or in the repository). Or paste a public key you already have.
- Create. Write down the **public IP address** it shows.

If it says "out of host capacity", try again later in the day, or the next day. After 2–3 days of no luck, tell Claude and we use the backup plan.

## 3. Open the web ports

**Networking → Virtual cloud networks →** your network **→ Subnet → Security List → Add ingress rules**. Add two rules:

- Source `0.0.0.0/0`, TCP, destination port `80`
- Source `0.0.0.0/0`, TCP, destination port `443`

## 4. Get a host name

The site needs a name for HTTPS (the padlock). Still to decide. Free and quick: duckdns.org, sign in, create a name such as `yourname.duckdns.org`, and set it to the server's public IP. Or a domain you own.

## 5. Tell Claude

Send Claude: the public IP, the host name and which file is your SSH key (the path, not its contents). Claude then installs the app with `deploy/linux/` (see its README): free HTTPS, the app runs under its own low-privilege account, daily backups, and checks. Then Claude re-runs the load test on the real server. You create the owner account yourself through an SSH tunnel.

## Backup plan

If Oracle has no free server: your PC runs the app and a free Cloudflare quick tunnel gives it a web address. The site is down when your PC is off or asleep, and the address changes on each restart.
