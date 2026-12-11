"""Scoped links from collaborative pieces to the existing editorial media library."""
import hashlib
import re

import account_registry
from editorial_access import Action
import editorial_collaboration as plans
import editorial_identity as ids
from editorial_workspace import check_csrf

_MEDIA = re.compile(r"[0-9a-f]{32}\Z")
_ACCEPTED = frozenset(("image/jpeg","image/png","video/mp4"))


def _scope(conn, token, space, action):
    if ids.authorized_actor(conn,action,space,session=token) is None:
        raise PermissionError("editorial space unavailable")


def _account(conn, space, business):
    if not conn.execute("SELECT 1 FROM editorial_space_account WHERE space_id=? AND business_id=?",
                        (space,business)).fetchone():
        raise LookupError("media account unavailable")
    try:
        account_registry.operational_account(conn,business)
    except account_registry.RegistryError:
        raise LookupError("media account unavailable") from None


def _asset(conn, resolver, space, business, media_id):
    _account(conn,space,business)
    if not isinstance(media_id,str) or not _MEDIA.fullmatch(media_id):
        raise ValueError("invalid editorial media id")
    data, mime = resolver(business).read_media(media_id)
    if mime not in _ACCEPTED:
        raise ValueError("unsupported editorial media")
    return data,mime


def list_catalog(path, resolver, token, space, business):
    with ids.transaction(path) as conn:
        _scope(conn,token,space,Action.VIEW)
        _account(conn,space,business)
        return resolver(business).collaboration_media()


def read_asset(path, resolver, token, space, business, media_id):
    with ids.transaction(path) as conn:
        _scope(conn,token,space,Action.VIEW)
        return _asset(conn,resolver,space,business,media_id)


def _refs(conn, resolver, space, business, media_ids):
    if (not isinstance(media_ids,(list,tuple)) or not 1 <= len(media_ids) <= 20
            or any(not isinstance(x,str) or not _MEDIA.fullmatch(x) for x in media_ids)
            or len(set(media_ids)) != len(media_ids)):
        raise ValueError("invalid media selection")
    refs = []
    for media_id in media_ids:
        data,_ = _asset(conn,resolver,space,business,media_id)
        refs.append({"id":business+":"+media_id,"sha256":hashlib.sha256(data).hexdigest()})
    return refs


def create(path, resolver, token, space, roadmap, business, format, media_ids, caption, at, csrf):
    check_csrf(token,"piece:create:"+space+":"+roadmap,csrf)
    with ids.transaction(path,write=True) as conn:
        _scope(conn,token,space,Action.CREATE)
        refs = _refs(conn,resolver,space,business,media_ids)
        return plans.create_piece(conn,space,roadmap,format,refs,caption,at,session=token)


def revise(path, resolver, token, space, piece, revision, business, format, media_ids, caption, at, csrf):
    check_csrf(token,"piece:revise:"+space+":"+piece,csrf)
    with ids.transaction(path,write=True) as conn:
        _scope(conn,token,space,Action.EDIT)
        refs = _refs(conn,resolver,space,business,media_ids)
        return plans.revise_piece(conn,space,piece,revision,format,refs,caption,at,session=token)


def review(path, resolver, token, space, piece, revision, csrf, *, approve_digest=None):
    mode = "submit" if approve_digest is None else "approve"
    check_csrf(token,"piece:"+mode+":"+space+":"+piece,csrf)
    with ids.transaction(path,write=True) as conn:
        _scope(conn,token,space,Action.EDIT if mode=="submit" else Action.APPROVE)
        snapshot = plans.get_piece(conn,space,piece,session=token)
        if snapshot["revision"] != revision:
            raise LookupError("piece changed")
        verify_revision_media(conn,resolver,space,snapshot)
        if mode=="submit":
            return plans.submit_piece(conn,space,piece,revision,session=token)
        return plans.approve_piece(conn,space,piece,revision,approve_digest,session=token)


def verify_revision_media(conn,resolver,space,snapshot):
    for ref in snapshot["content"]["media"]:
        business, sep, media_id = ref["id"].partition(":")
        if not sep:
            raise LookupError("media account unavailable")
        data,_ = _asset(conn,resolver,space,business,media_id)
        if hashlib.sha256(data).hexdigest() != ref["sha256"]:
            raise LookupError("media no longer matches the revision")
