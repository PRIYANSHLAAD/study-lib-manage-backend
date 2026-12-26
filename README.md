# Study Library API

## Owner authentication

Create owner accounts through Django admin or `createsuperuser`. Owners log in
with their username and password:

```http
POST /api/auth/login/
Content-Type: application/json

{"username": "owner", "password": "your-password"}
```

The response contains a token. Send it on authenticated API requests as
`Authorization: Token <token>`. DRF endpoints require authentication by
default.

## Owner-scoped features

Every owner-owned model should inherit `common.models.OwnerScopedModel`, and
its CRUD API should inherit `common.viewsets.OwnerScopedModelViewSet`. This
filters reads and object lookups to the authenticated owner and assigns the
owner from the request on creation; never accept an owner ID from API input.
Custom API views that access owner-owned data must apply the same owner filter.
