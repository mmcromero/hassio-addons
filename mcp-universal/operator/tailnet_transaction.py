"""Glue between owner approvals and the exact conditional Tailnet plan.

Called by the protected operator, not direct MCP. API credentials and native
GET/validate/CAS adapter must remain outside agent reach. No real network here.
"""
from owner_operations import Binding,sha,require,DecisionError
from tailnet_policy import Plan,Profile,apply_plan,add_grant,remove_grant

def binding_for(agent,plan,prior_id=None):
    require(isinstance(plan,Plan) and plan.operation in ('add','remove'),'plan_invalid')
    if plan.operation=='add':
        require(prior_id is None,'prior_invalid');revision=sha(plan.receipt())
    else:
        require(isinstance(prior_id,str) and len(prior_id)==32,'prior_required')
        revision=sha({'plan':plan.receipt(),'prior_request':prior_id})
    return Binding(agent,'tailnet_'+plan.operation,plan.profile,plan.profile_revision,revision,prior_id or '')

def prepare(profile,api,operation,store=None,prior_id=None):
    """Read-only preparation; full policy remains private."""
    require(isinstance(profile,Profile),'profile_invalid')
    try:
        raw,etag=api.get()
        if operation=='add':return add_grant(raw,etag,profile)
        require(operation=='remove' and store is not None,'operation_invalid')
        return remove_grant(raw,etag,profile,store.verified_receipt(prior_id))
    except Exception:raise DecisionError('policy_prepare_failed') from None

def execute(store,rid,agent,profile,plan,api,prior_id=None):
    binding=binding_for(agent,plan,prior_id)
    require(store.status(agent,rid)=='approved','operation_not_approved')
    require(isinstance(profile,Profile) and profile.revision()==plan.profile_revision,'profile_changed')
    prior=store.verified_receipt(prior_id) if plan.operation=='remove' else None
    # Claim first, then native validation/ETag and post-read; even a transport
    # exception after POST is uncertain. No automatic rebase or retry.
    execution=store.claim(rid,binding)
    outcome='uncertain';verified=False
    try:
        outcome=apply_plan(plan,plan.receipt(),profile,api,prior_receipt=prior)
        verified=outcome in ('verified','already_present','already_absent')
    except Exception:outcome='uncertain'
    finally:
        status=store.finish(execution,verified,plan.receipt() if verified and plan.operation=='add' else None)
    return {'request_id':rid,'status':status,'outcome':outcome}
