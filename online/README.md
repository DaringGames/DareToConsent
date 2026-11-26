Online version of Dare to Consent (prototype).

Overview
- Node.js + Express serves static client and Socket.IO for realtime.
- Rooms use three-word codes for easy joining and QR codes for sharing.
- Flow: Lobby → Theme Elimination → Main Loop (dare selection, submissions, completion, escalation).

Run
- npm install
- npm start
- Open http://localhost:3001/playonline to play or http://localhost:3001/ for the print edition.

Notes
- No database; room state in memory until server restarts.
- Logs contain room and player IDs for debugging only.

Production hosting: shared Lightsail server with Nginx and PM2. Configure the SSH host, key path and domain in the git-ignored root `.env`; see `../env.example`. The shared [operations guide](https://github.com/dacoinminster/PoliticianMadlibs/blob/main/ops/HOSTING.md) documents backups and recovery. Room state remains in memory across normal requests and resets on process restart.
