# Student test from the founder's PC

Decided 1 January 2027: Submitoo goes live for the public from this PC, with open sign-up (no invitation codes). Oracle refused the sign-up; a free server later is undecided. A free Cloudflare quick tunnel gives the app an `https://….trycloudflare.com` address; nothing is opened on the home router.

## Before going online

`start-beta.ps1 -Online` refuses to start until the first three are done.

1. `static/privacy.html` is final: operator, contact address, beta end date, this PC in Germany as the hosting place, and Cloudflare as the service that carries the traffic (it decrypts and re-encrypts it on the way, so it could technically see it).
2. The owner account exists: run the script without `-Online` and open http://127.0.0.1:8765, press **Sign in** and create it there.
3. `tools\cloudflared.exe` is the checked version: 2026.12.2, `cloudflared-windows-amd64.exe`, SHA-256 `6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264`, from https://github.com/cloudflare/cloudflared/releases.
4. The PC is plugged in, does not sleep, and its lid stays open.

## Run

```powershell
.\stop.ps1                                                  # the everyday app uses the same ports
.\deploy\windows\start-beta.ps1                             # this PC only
.\stop.ps1 -Beta
.\deploy\windows\start-beta.ps1 -Online                     # public link; 31 accounts = owner + 30 (-MaxAccounts to change)
.\stop.ps1 -Beta                                            # closes the link too
```

The script checks through the public link that owner setup and cross-site requests are refused, and closes everything if a check fails. Test data stays in `runtime\beta`, apart from the everyday app. The detector is never loaded (the page shows "Not trained yet") and web search stays off. The similarity checker does look for papers: it sends key words from sentences that need a source to OpenAlex, Europe PMC and Crossref (to switch this off, set `WRITINGLAB_FIND_SOURCES` to `0` before starting). Each person except the owner can check 5,000 words in any 24 hours, all tools together (`-DailyWords`). Anyone can sign up while there is room, at most 3 new accounts per network address a day. Student accounts with no sign-in for 12 months are deleted with their documents.

## Look after accounts

```powershell
$env:WRITINGLAB_DATA = "$PWD\runtime\beta"      # without this line the commands act on the everyday app
.\.venv\Scripts\python.exe -m writinglab.maintenance accounts
.\.venv\Scripts\python.exe -m writinglab.maintenance reset-password --name STUDENT
.\.venv\Scripts\python.exe -m writinglab.maintenance delete-account --name STUDENT
.\.venv\Scripts\python.exe -m writinglab.maintenance delete-students --confirm   # end of the test
Remove-Item Env:WRITINGLAB_DATA
```

Deleting cannot be undone. Backups made earlier still hold the data until the app has made newer ones and removed copies older than two days; at the end of the test, also delete `runtime\beta` by hand.

## Limits

- Cloudflare offers quick tunnels for testing only, with no uptime guarantee. The address changes on every start, so students need the new link each time.
- The app runs under the founder's own Windows account, not a separate low-privilege one as on the Linux server. Uploaded files are still read in a separate, limited process. Keep the group small and personally known.
- Backups in `runtime\beta\backups` are on the same disk: they do not protect against losing the PC.
