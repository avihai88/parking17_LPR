# Vehicle management for the Hikvision LPR camera (website)

A web page with four tabs:
- **הוספה**: plate + apartment + בעלים/שוכר/פועל (name and phone optional)
- **החלפה**: old plate → new plate. The apartment, status and name stay the same.
- **הסרה**: remove a plate. It asks for confirmation first.
- **חיפוש**: find cars by plate or by apartment number.

The page asks for the camera's public IP address, port, username and password. The site stores none of them.
The IP and port are remembered in the browser on each device (localStorage); a link on the page clears them.
It works the way you do it by hand: it exports the list from the camera, changes it, imports it back,
and then exports again to confirm the change is really there.
New cars get: allow list (1) and expiry 2050-12-31 (see `new_row_defaults` in `config.json`).

**Backup:** after each change, the page offers a download of the list as it was before.
If something goes wrong, import that file in the camera's own web page.

**בדיקה בלבד:** tick this box to see the change and download the new file without sending anything to the camera.

## Putting it online (Vercel, free)
1. Put this folder in a GitHub repository.
2. Sign up at vercel.com with your GitHub account. Choose **Add New → Project**, and pick the repository.
3. Leave all the settings as they are and click **Deploy**. You'll get an address like `https://lpr-xxxx.vercel.app`.
4. Give that address to building management, together with a camera user made for them (not admin).

When you push changes to GitHub, Vercel updates the site by itself.

## Camera user for management
In the camera's web page (Configuration → System → User Management), add a user, for example `management`.
That user needs permission to change settings / the plate list. Each person logs in with it on the website.

## Files
- `app.py`: the web page
- `lpr.py`: talks to the camera and edits the list
- `config.json`: column names and defaults (no address, no passwords)
- `api/index.py`, `vercel.json`: what Vercel needs to run it

To try it on your own computer: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python app.py`
(set `LPR_ALLOW_LOCAL=1` to allow a local camera address; never set it on Vercel)
