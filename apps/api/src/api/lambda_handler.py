from mangum import Mangum

from api.app import app

# Same app as the local dev server; Mangum adapts Function URL / HTTP API events.
handler = Mangum(app, lifespan="off")
