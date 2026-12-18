from mangum import Mangum

from api.app import app

# Same app as the local dev server; Mangum adapts Function URL / HTTP API events.
# lifespan="on" runs the app's startup check (database configured), so a
# misconfigured deploy fails every invocation, /health included.
handler = Mangum(app, lifespan="on")
