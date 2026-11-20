from remotefit.ingest.adapters.ashby import Ashby
from remotefit.ingest.adapters.base import SourceAdapter
from remotefit.ingest.adapters.greenhouse import Greenhouse
from remotefit.ingest.adapters.lever import Lever

ADAPTERS: dict[str, SourceAdapter] = {
    "greenhouse": Greenhouse(),
    "lever": Lever(),
    "ashby": Ashby(),
}
