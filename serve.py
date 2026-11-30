"""Start the local GIS workbench. The original static app remains at /legacy/."""

import argparse
from pathlib import Path

from census.geometry import Geometry
from census.server import Server
from census.service import Service
from census.source import Source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8922)
    parser.add_argument("--state", type=Path, default=Path(".runtime/review"))
    args = parser.parse_args()
    world = Geometry(Source())
    service = Service(args.state, world)
    try:
        server = Server(("127.0.0.1", args.port), service)
        print(f"Cable Census: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
    finally:
        service.close()


if __name__ == "__main__":
    main()
