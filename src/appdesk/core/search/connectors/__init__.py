"""Connector implementations package."""

from appdesk.core.search.connectors.arbeitsagentur import ArbeitsagenturConnector
from appdesk.core.search.connectors.ausbildung import AusbildungConnector
from appdesk.core.search.connectors.indeed import IndeedConnector
from appdesk.core.search.connectors.base import BaseConnector
from appdesk.core.search.connectors.registry import ConnectorRegistry

__all__ = [
    "ArbeitsagenturConnector",
    "AusbildungConnector",
    "BaseConnector",
    "ConnectorRegistry",
    "IndeedConnector",
]
