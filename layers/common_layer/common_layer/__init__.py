"""Shared and utility code for the SP-API client-secret rotation service.

Packaged as a Lambda layer and importable as `common_layer` at runtime; the local
onboarding scripts import the same modules directly. Contains the reusable pieces:
the credentials value object, LWA token exchange, notification parsing, an HTTP
client factory, logging setup, SQS event types, and the service's error hierarchy.
"""
