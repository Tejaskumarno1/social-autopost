"""
One-time helper: log in as your YouTube channel owner and print a refresh token.

Run on your own PC:
    pip install google-auth-oauthlib
    python get_youtube_token.py client_secret.json

client_secret.json = the OAuth "Desktop app" credentials file downloaded from
Google Cloud Console. Keep it and the printed token private (never commit them).
"""
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

if len(sys.argv) != 2:
    sys.exit("usage: python get_youtube_token.py client_secret.json")

flow = InstalledAppFlow.from_client_secrets_file(
    sys.argv[1], scopes=["https://www.googleapis.com/auth/youtube.upload"]
)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")

if not creds.refresh_token:
    sys.exit("No refresh token returned. Remove the app at myaccount.google.com/permissions and run again.")

# Written to a private, git-ignored file so the values are never printed on screen
# (safe for screen recording). Copy them into GitHub Secrets, then delete the file.
with open("youtube_secrets.txt", "w", encoding="utf-8") as f:
    f.write(f"YT_CLIENT_ID={creds.client_id}\n")
    f.write(f"YT_CLIENT_SECRET={creds.client_secret}\n")
    f.write(f"YT_REFRESH_TOKEN={creds.refresh_token}\n")

print("\nDone. Saved to youtube_secrets.txt (not shown here).")
print("Add the three values as GitHub repo secrets, then delete that file.")
