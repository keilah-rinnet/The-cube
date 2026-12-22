# Trading Bot Control Center

React/Vite frontend for the Python trading bot in the parent directory.

## Run locally

```powershell
cd frontend
npm install
npm run dev
```

Start the backend API from the parent folder:

```powershell
uvicorn api_server:app --reload --port 8000
```

The frontend calls the API for safe broker connection checks and paper-mode
state. Broker credentials remain in backend environment variables; the browser
never receives them and the API never submits orders from the connection check.
