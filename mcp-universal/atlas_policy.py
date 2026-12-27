"""Atlas provider-independent closed catalog and per-principal policies.

Exact names captured from the 206-tool native connector 2026-12-24/25.
A catalog classification never itself grants a tool; the broker intersects
live upstream, canonical Dot route, owner panel and exact conditional grants.
No network calls or credentials in this module.
"""
from __future__ import annotations
import base64, hashlib, json, re
from urllib.parse import urlsplit, parse_qs, urlencode
from jsonschema import Draft202012Validator
from mcp import types

ATLAS_READ = frozenset((
    'awfah-actions-list-actions',
    'awfah-appearance-list-menu-items',
    'awfah-appearance-list-menu-locations',
    'awfah-appearance-list-menus',
    'awfah-appearance-list-sidebars',
    'awfah-appearance-list-widgets',
    'awfah-blocks-get-block',
    'awfah-blocks-get-blocks',
    'awfah-changes-list-recent-changes',
    'awfah-comments-get-comment',
    'awfah-comments-list-comments',
    'awfah-content-model-list-terms',
    'awfah-content-model-list-types',
    'awfah-cpt-wp-get-cpt',
    'awfah-cpt-wp-list-post-types',
    'awfah-find-replace-find-in-content',
    'awfah-media-wp-get-media',
    'awfah-media-wp-list-media',
    'awfah-media-wp-search-media',
    'awfah-options-list-plugins',
    'awfah-pages-wp-get-page',
    'awfah-pages-wp-pages-search',
    'awfah-plugins-list-plugins',
    'awfah-plugins-list-themes',
    'awfah-posts-wp-get-post',
    'awfah-posts-wp-list-categories',
    'awfah-posts-wp-list-tags',
    'awfah-posts-wp-posts-search',
    'awfah-rest-api-get-function-details',
    'awfah-rest-api-list-api-functions',
    'awfah-revisions-get-revision',
    'awfah-revisions-list-revisions',
    'awfah-security-get-security-checklist',
    'awfah-settings-get-site-settings',
    'awfah-settings-wp-get-settings',
    'awfah-site-data-get-autoload-report',
    'awfah-site-data-get-cleanup-report',
    'awfah-site-data-list-tables',
    'awfah-site-get-plugin-info',
    'awfah-site-get-site-info',
    'awfah-site-get-theme-info',
    'awfah-store-wc-get-bulk-job',
    'awfah-store-wc-get-coupon',
    'awfah-store-wc-get-product',
    'awfah-store-wc-list-coupons',
    'awfah-store-wc-list-order-notes',
    'awfah-store-wc-list-product-brands',
    'awfah-store-wc-list-product-categories',
    'awfah-store-wc-list-product-tags',
    'awfah-store-wc-orders-search',
    'awfah-store-wc-products-search',
    'awfah-store-wc-reports-coupons-totals',
    'awfah-store-wc-reports-customers-totals',
    'awfah-store-wc-reports-orders-totals',
    'awfah-store-wc-reports-products-totals',
    'awfah-store-wc-reports-reviews-totals',
    'awfah-store-wc-reports-sales',
    'awfah-users-get-role',
    'awfah-users-list-roles',
    'awfah-users-wp-get-current-user',
    'awfah-users-wp-get-user',
    'awfah-users-wp-users-search',
    'core-get-environment-info',
    'core-get-site-info',
    'core-get-user-info',
    'jetpack-forms-get-form',
    'jetpack-forms-get-status-counts',
    'jetpack-forms-list-forms',
    'mailpoet-get-sending-status',
    'mailpoet-get-unsubscribe-trend',
    'mailpoet-get-woocommerce-marketing-status',
    'mailpoet-list-recent-newsletters',
    'mailpoet-list-woocommerce-automation-templates',
    'woocommerce-google-analytics-integration-get-tracking-settings',
    'woocommerce-order-notes-query',
    'woocommerce-orders-query',
    'woocommerce-products-query',
))

ATLAS_READ_SCOPED = frozenset((
    'awfah-content-model-get-item',
    'awfah-content-model-get-meta',
    'awfah-content-model-list-items',
    'awfah-images-find-images',
    'awfah-media-wp-get-media-file',
    'awfah-options-get-option',
    'awfah-options-list-options',
    'awfah-panels-get-preview-status',
    'awfah-plugins-get-theme-preview-link',
    'awfah-site-data-list-files',
    'awfah-site-data-read-file',
    'awfah-site-data-read-query',
    'awfah-site-get-user-info',
    'awfah-site-view-analyze-page-speed',
    'awfah-site-view-get-page-html',
    'awfah-snippets-get-snippet',
    'awfah-snippets-list-snippets',
    'jetpack-forms-get-responses',
))

ATLAS_PROVIDER = frozenset((
    'awfah-content-analyze-post',
    'awfah-content-focus-keywords',
    'awfah-content-generate-alt-text',
    'awfah-content-generate-content',
    'awfah-content-generate-excerpt',
    'awfah-content-generate-feature-image',
    'awfah-content-lsi-keywords',
    'awfah-content-suggest-titles',
    'awfah-content-summarize',
))

ATLAS_WRITE_ROUTINE = frozenset((
    'awfah-appearance-create-menu',
    'awfah-appearance-create-menu-item',
    'awfah-appearance-create-widget',
    'awfah-appearance-delete-menu',
    'awfah-appearance-delete-menu-item',
    'awfah-appearance-delete-widget',
    'awfah-appearance-update-menu',
    'awfah-appearance-update-menu-item',
    'awfah-appearance-update-widget',
    'awfah-blocks-add-block',
    'awfah-blocks-move-block',
    'awfah-blocks-remove-block',
    'awfah-blocks-update-block',
    'awfah-comments-moderate-comment',
    'awfah-comments-reply-to-comment',
    'awfah-comments-trash-comment',
    'awfah-comments-update-comment',
    'awfah-media-wp-delete-media',
    'awfah-media-wp-update-media',
    'awfah-media-wp-upload-media',
    'awfah-pages-wp-add-page',
    'awfah-pages-wp-delete-page',
    'awfah-pages-wp-update-page',
    'awfah-posts-wp-add-category',
    'awfah-posts-wp-add-post',
    'awfah-posts-wp-add-tag',
    'awfah-posts-wp-delete-category',
    'awfah-posts-wp-delete-post',
    'awfah-posts-wp-delete-tag',
    'awfah-posts-wp-update-category',
    'awfah-posts-wp-update-post',
    'awfah-posts-wp-update-tag',
    'awfah-revisions-restore-revision',
    'awfah-store-wc-add-order-note',
    'awfah-store-wc-add-product',
    'awfah-store-wc-add-product-brand',
    'awfah-store-wc-add-product-category',
    'awfah-store-wc-add-product-tag',
    'awfah-store-wc-create-coupon',
    'awfah-store-wc-delete-coupon',
    'awfah-store-wc-delete-product',
    'awfah-store-wc-delete-product-brand',
    'awfah-store-wc-delete-product-category',
    'awfah-store-wc-delete-product-tag',
    'awfah-store-wc-set-order-status',
    'awfah-store-wc-update-coupon',
    'awfah-store-wc-update-product',
    'awfah-store-wc-update-product-brand',
    'awfah-store-wc-update-product-category',
    'awfah-store-wc-update-product-tag',
    'jetpack-forms-bulk-update-responses',
    'jetpack-forms-create-form',
    'jetpack-forms-delete-form',
    'jetpack-forms-update-response',
    'woocommerce-order-add-note',
    'woocommerce-order-update-status',
    'woocommerce-product-create',
    'woocommerce-product-delete',
    'woocommerce-product-update',
))

ATLAS_WRITE_SCOPED = frozenset((
    'awfah-changes-redo-change',
    'awfah-changes-undo-change',
    'awfah-content-model-create-item',
    'awfah-content-model-create-term',
    'awfah-content-model-delete-item',
    'awfah-content-model-delete-meta',
    'awfah-content-model-delete-term',
    'awfah-content-model-update-item',
    'awfah-content-model-update-meta',
    'awfah-content-model-update-term',
    'awfah-cpt-wp-add-cpt',
    'awfah-cpt-wp-cpt-search',
    'awfah-cpt-wp-delete-cpt',
    'awfah-cpt-wp-update-cpt',
    'awfah-find-replace-replace-in-content',
    'awfah-images-import-image',
    'awfah-options-update-option',
    'awfah-plugins-activate-plugin',
    'awfah-plugins-deactivate-plugin',
    'awfah-plugins-delete-plugin',
    'awfah-plugins-delete-theme',
    'awfah-plugins-install-plugin',
    'awfah-plugins-install-theme',
    'awfah-plugins-switch-theme',
    'awfah-plugins-update-plugin',
    'awfah-plugins-update-theme',
    'awfah-settings-wp-update-settings',
    'awfah-snippets-deactivate-snippet',
    'awfah-snippets-delete-snippet',
    'awfah-snippets-save-snippet',
    'awfah-store-wc-bulk-update-products',
    'awfah-store-wc-create-refund',
    'awfah-store-wc-stop-bulk-job',
    'awfah-users-set-user-role',
    'awfah-users-wp-add-user',
    'awfah-users-wp-delete-user',
    'awfah-users-wp-update-current-user',
    'awfah-users-wp-update-user',
))

ATLAS_BRIDGE = frozenset((
    'awfah-actions-run-action',
    'awfah-panels-show-approval-panel',
    'awfah-panels-show-preview-panel',
    'awfah-panels-show-upload-panel',
    'awfah-rest-api-run-api-function',
))

ATLAS_NATIVE = ATLAS_READ|ATLAS_READ_SCOPED|ATLAS_PROVIDER|ATLAS_WRITE_ROUTINE|ATLAS_WRITE_SCOPED|ATLAS_BRIDGE
assert len(ATLAS_NATIVE)==206 and sum(map(len,(ATLAS_READ,ATLAS_READ_SCOPED,ATLAS_PROVIDER,ATLAS_WRITE_ROUTINE,ATLAS_WRITE_SCOPED,ATLAS_BRIDGE)))==206

# Read tools that need exact owner-scoped approval to access private/highly
# privileged surfaces. Some names remain in the catalog inventory only until
# their specialized operation implementation (D5-C).
ATLAS_READ_SCOPED_READY=ATLAS_READ_SCOPED-{
 "awfah-panels-get-preview-status","awfah-site-data-read-query"}
ATLAS_READ_GRANT_REQUIRED=frozenset(("awfah-site-data-read-file","awfah-site-get-user-info",
 "awfah-site-view-analyze-page-speed","awfah-snippets-get-snippet"))
ATLAS_READ_CANDIDATE=ATLAS_READ|ATLAS_READ_SCOPED_READY
ATLAS_PUBLIC_OPTIONS=frozenset(("blogname","blogdescription","date_format","time_format","timezone_string",
 "start_of_week","permalink_structure","posts_per_page","show_on_front","page_on_front","page_for_posts",
 "default_category","default_comment_status","default_ping_status","woocommerce_currency","woocommerce_weight_unit",
 "woocommerce_dimension_unit","woocommerce_price_num_decimals","woocommerce_price_decimal_sep","woocommerce_price_thousand_sep",
 "woocommerce_currency_pos","woocommerce_calc_taxes","woocommerce_tax_display_shop","woocommerce_tax_display_cart"))
ATLAS_PUBLIC_META=frozenset(("_sku","_price","_regular_price","_sale_price","_stock","_stock_status","_manage_stock",
 "_weight","_length","_width","_height","_thumbnail_id","_wp_attachment_image_alt","_yoast_wpseo_title",
 "_yoast_wpseo_metadesc","_yoast_wpseo_focuskw","rank_math_title","rank_math_description","rank_math_focus_keyword"))
ATLAS_CONTENT_TYPES=frozenset(("post","page","product","product_variation","attachment","shop_coupon","elementor_library",
 "wp_block","wp_navigation"))
ATLAS_TAXONOMIES=frozenset(("category","post_tag","product_cat","product_tag","product_brand","product_type",
 "product_visibility","nav_menu"))
ATLAS_SLUG=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$"
ATLAS_KEY=r"^[A-Za-z0-9_.-]{1,128}$"
ATLAS_SECRET_KEY=re.compile(r"(?i)(?:password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|(?:^|[_-])token(?:$|[_-])|authorization|private[_-]?key|consumer[_-]?(?:key|secret)|client[_-]?secret|cookie|nonce|session[_-]?token|webhook[_-]?secret|smtp[_-]?pass|user_pass|wp_capabilities)")
ATLAS_SECRET_TEXT=re.compile(r"""(?i)(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|\bBearer\s+[^\s]{12,}|\b(?:gh[pousr]_|github_pat_|sk_live_|sk_test_|sk-proj-|sk-)[A-Za-z0-9_-]{16,}|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+|(?:nonce|password|api[_-]?key|token)["\']?\s*[:=]\s*["\'][^"\']+|https?://[^/\s]+@|[?&](?:token|password|secret|signature|auth|nonce|api_key|key)=)""")
ATLAS_CONTROL_ARGS=frozenset(("dry_run","confirm_token","continue_preview"))
ATLAS_EMPTY_READ=frozenset(("awfah-site-get-plugin-info","awfah-site-get-theme-info","awfah-site-get-user-info",
 "awfah-rest-api-list-api-functions","awfah-settings-get-site-settings","awfah-settings-wp-get-settings"))
ATLAS_SAFE_LOCAL_ROOT=re.compile(r"^(?:plugin|theme):[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
ATLAS_RESOURCE_PATH=re.compile(r"^[A-Za-z0-9_./-]{1,320}$")
ATLAS_PRIVATE_FILENAME=re.compile(r"(?i)(?:^|/)(?:\.env(?:\.|$)|wp-config\.php$|\.git(?:/|$)|.*(?:credential|secret|private[_-]?key|password)[^/]*$|.*\.(?:pem|key|p12|pfx|sql|zip|tar|gz|log)$)")
def atlas_owner_grants(route):
    return (route or {}).get("atlas_grants",{})
def atlas_exact_digest(args):
    # Confirmation/preview tokens are separate capabilities. No stored token
    # or nonce in the owner grant. All remaining action args including dry_run
    # are bound by canonical digest.
    clean={k:v for k,v in args.items() if k not in ("confirm_token","continue_preview")}
    return hashlib.sha256(json.dumps(clean,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def atlas_has_grant(route,name,args):
    return atlas_exact_digest(args) in atlas_owner_grants(route).get(name,[])
def validate_atlas_grants(route):
    grants=atlas_owner_grants(route)
    if not isinstance(grants,dict) or set(grants)-(ATLAS_READ_SCOPED|ATLAS_WRITE_SCOPED|ATLAS_BRIDGE|ATLAS_PROVIDER|ATLAS_ROUTINE_GRANT_REQUIRED):
        raise ValueError("Atlas grants require exact reviewed tool")
    for name,values in grants.items():
        if not isinstance(values,list) or not 1<=len(values)<=100 or any(not isinstance(x,str) or not re.fullmatch(r"[a-f0-9]{64}",x) for x in values) or len(values)!=len(set(values)):
            raise ValueError("Atlas grant requires exact canonical argument digest")
    return grants
def atlas_scope_values(value,*,depth=0,budget=None,keep_controls=False):
    if budget is None:budget=[12000]
    budget[0]-=1
    if budget[0]<0 or depth>25:raise PermissionError("Atlas payload structure too large")
    if value is None or type(value) in (bool,int,float):return value
    if isinstance(value,str):
        if len(value)>100000 or ATLAS_SECRET_TEXT.search(value):raise PermissionError("Private/oversized Atlas value")
        return value
    if isinstance(value,list):
        return [atlas_scope_values(x,depth=depth+1,budget=budget,keep_controls=keep_controls) for x in value]
    if isinstance(value,dict):
        out={}
        for key,v in value.items():
            if not isinstance(key,str) or len(key)>256:raise PermissionError("Invalid Atlas field")
            if ATLAS_SECRET_KEY.search(key) and not (keep_controls and key=="confirm_token"):
                raise PermissionError("Private Atlas field")
            out[key]=atlas_scope_values(v,depth=depth+1,budget=budget,keep_controls=keep_controls)
        return out
    raise PermissionError("Unsupported Atlas value")
def atlas_root_path(root,path=None):
    if not isinstance(root,str) or not ATLAS_SAFE_LOCAL_ROOT.fullmatch(root):raise PermissionError("Exact plugin/theme root required")
    if path is None or path=="":return ""
    kind,slug=root.split(":",1);prefix="wp-content/"+("plugins" if kind=="plugin" else "themes")+"/"+slug
    if not isinstance(path,str) or not ATLAS_RESOURCE_PATH.fullmatch(path) or path.startswith("/") or any(x in (".","..","") for x in path.rstrip("/").split("/")) or ATLAS_PRIVATE_FILENAME.search(path.rstrip("/")):
        raise PermissionError("Private or unsafe file path")
    # Atlas 2.0.7 File_Reader resolves paths relative to the selected
    # plugin/theme folder (and returns relative names). The earlier
    # gateway expected WP-root-relative paths, which the origin rejected.
    # Honor the native path; translate only an exact legacy same-root path.
    path=path.rstrip("/")
    if path==prefix:return ""
    if path.startswith(prefix+"/"):path=path[len(prefix)+1:]
    elif path=="wp-content" or path.startswith("wp-content/"):raise PermissionError("File must remain within exact WordPress root")
    if any(x in (".","..","") or x.startswith(".") for x in path.split("/")) or ATLAS_PRIVATE_FILENAME.search(path):
        raise PermissionError("Private or unsafe file path")
    return path
def atlas_same_site(value):
    if not isinstance(value,str) or len(value)>2048:raise PermissionError("Exact site URL required")
    u=urlsplit(value)
    if u.scheme:
        if u.scheme!="https" or u.hostname!="umdoislab.com.br" or u.username or u.password or u.port not in (None,443):raise PermissionError("Only owned site")
    elif u.netloc or not u.path.startswith("/") or value.startswith("//"):raise PermissionError("Only same-site path")
    if "\\" in value or ".." in u.path or "%" in u.path or ATLAS_SECRET_TEXT.search(value):raise PermissionError("Unsafe site URI")
def atlas_read_policy(tool,args,route,schema):
    if tool not in ATLAS_READ_CANDIDATE:raise PermissionError("Atlas read not implemented")
    a=dict(args or {})
    if set(a)&ATLAS_CONTROL_ARGS:raise PermissionError("Read cannot create previews or approve writes")
    a=atlas_scope_values(a)
    if len(json.dumps(a,ensure_ascii=False).encode())>65536:raise PermissionError("Atlas argument limit")
    if tool in ATLAS_EMPTY_READ and a:raise PermissionError("Read accepts no arbitrary arguments")
    if "per_page" in a and (type(a["per_page"]) is not int or not 1<=a["per_page"]<=20):raise PermissionError("Page limit 20")
    if "page" in a and (type(a["page"]) is not int or not 1<=a["page"]<=10000):raise PermissionError("Invalid page")
    if "per_page" in schema.get("properties",{}) and "per_page" not in a:a["per_page"]=10
    if tool in ATLAS_READ_GRANT_REQUIRED and not atlas_has_grant(route,tool,a):raise PermissionError("Exact Atlas reading grant required")
    if tool=="awfah-plugins-get-theme-preview-link":
        theme=a.get("theme")
        if set(a)!={"theme"} or not isinstance(theme,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}",theme) or ".." in theme:
            raise PermissionError("Exact installed theme slug required")
    if tool=="awfah-options-get-option" and a.get("name") not in ATLAS_PUBLIC_OPTIONS:raise PermissionError("Option outside safe field list")
    if tool=="awfah-options-list-options":
        if a.get("with_values") is True:raise PermissionError("Option values only via safe named option")
        a["with_values"]=False
    if tool=="awfah-content-model-get-meta":
        if a.get("object") not in ("post","term") or a.get("key") not in ATLAS_PUBLIC_META:raise PermissionError("Exact nonprivate metadata key required")
    if tool=="awfah-content-model-list-items":
        if a.get("post_type") not in ATLAS_CONTENT_TYPES and not atlas_has_grant(route,tool,a):raise PermissionError("Exact custom type grant required")
        if "meta_key" in a and a["meta_key"] not in ATLAS_PUBLIC_META:raise PermissionError("Metadata search outside safe list")
        if "meta_value" in a and "meta_key" not in a:raise PermissionError("Metadata filter requires key")
    if tool=="awfah-content-model-list-terms":
        if a.get("taxonomy") not in ATLAS_TAXONOMIES and not atlas_has_grant(route,tool,a):raise PermissionError("Exact custom taxonomy grant required")
    if tool=="awfah-images-find-images":
        if a.get("source") not in ("openverse",) and not atlas_has_grant(route,tool,a):raise PermissionError("Only explicit Openverse or approved source")
    if tool=="awfah-media-wp-get-media-file":
        if a.get("size") not in ("thumbnail","medium","large","full",None):raise PermissionError("Invalid image size")
        a.setdefault("size","medium")
    if tool in ("awfah-site-data-list-files","awfah-site-data-read-file"):
        # Grant matching above deliberately uses the exact caller-supplied
        # arguments, before translating any legacy path for the origin.
        a["path"]=atlas_root_path(a.get("root"),a.get("path"))
        if tool=="awfah-site-data-read-file" and not a["path"]:raise PermissionError("Exact file required")
    if tool in ("awfah-site-view-get-page-html","awfah-site-view-analyze-page-speed"):
        if "url" in a and "post_id" in a:raise PermissionError("Choose URL or post")
        if "url" in a:atlas_same_site(a["url"])
        if a.get("logged_in") or a.get("bypass_cache"):raise PermissionError("Preview/cache bypass requires separate private workflow")
    if tool=="jetpack-forms-get-responses" and not (a.get("ids") or a.get("parent")):
        raise PermissionError("Exact form/replies required")
    if tool=="awfah-rest-api-get-function-details":
        route_name=a.get("route","")
        if not isinstance(route_name,str) or not route_name.startswith("/") or ".." in route_name or "?" in route_name or len(route_name)>240:raise PermissionError("REST metadata route invalid")
    if tool in ("awfah-users-wp-get-user","awfah-users-wp-users-search") and a.get("context")=="edit":
        raise PermissionError("User edit context not a general read")
    return a
def atlas_read_schema(tool,schema):
    if tool in ATLAS_EMPTY_READ:return {"type":"object","properties":{},"additionalProperties":False}
    if tool=="awfah-plugins-get-theme-preview-link":
        return {"type":"object","properties":{"theme":{"type":"string","pattern":r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$"}},"required":["theme"],"additionalProperties":False}
    props=dict(schema.get("properties",{}))
    for k in ATLAS_CONTROL_ARGS:props.pop(k,None)
    if "per_page" in props:props["per_page"]={"type":"integer","minimum":1,"maximum":20,"default":10}
    if tool in ("awfah-site-data-list-files","awfah-site-data-read-file") and "path" in props:
        props["path"]={**props["path"],"description":"Path relative to the selected plugin/theme root, e.g. src/index.php; no absolute paths or traversal."}
    if tool=="awfah-options-get-option":props["name"]={"enum":sorted(ATLAS_PUBLIC_OPTIONS)}
    if tool=="awfah-options-list-options":props["with_values"]={"const":False}
    if tool=="awfah-content-model-get-meta":
        props["object"]={"enum":["post","term"]};props["key"]={"enum":sorted(ATLAS_PUBLIC_META)}
    if tool=="awfah-site-view-get-page-html":
        if "logged_in" in props:props["logged_in"]={"const":False}
        if "bypass_cache" in props:props["bypass_cache"]={"const":False}
    if tool in ("awfah-users-wp-get-user","awfah-users-wp-users-search"):props["context"]={"enum":["view","embed"]}
    if tool=="awfah-content-model-list-items" and "meta_key" in props:props["meta_key"]={"enum":sorted(ATLAS_PUBLIC_META)}
    required=[k for k in schema.get("required",[]) if k in props]
    if tool=="awfah-content-model-get-meta" and "key" not in required:required.append("key")
    return {**schema,"type":"object","properties":props,"required":required,"additionalProperties":False}
def atlas_clean_read(value,*,depth=0,budget=None,omissions=None):
    if budget is None:budget=[12000]
    if omissions is None:omissions=[0]
    budget[0]-=1
    if budget[0]<0 or depth>25:raise PermissionError("Atlas result too large")
    if value is None or type(value) in (bool,int,float):return value
    if isinstance(value,str):
        if len(value)>100000:raise PermissionError("Atlas text too large")
        if ATLAS_SECRET_TEXT.search(value):
            omissions[0]+=1;return "[valor privado omitido]"
        return value
    if isinstance(value,list):return [atlas_clean_read(v,depth=depth+1,budget=budget,omissions=omissions) for v in value]
    if isinstance(value,dict):
        out={}
        for k,v in value.items():
            if not isinstance(k,str) or len(k)>256:raise PermissionError("Atlas result field invalid")
            if ATLAS_SECRET_KEY.search(k):omissions[0]+=1;continue
            out[k]=atlas_clean_read(v,depth=depth+1,budget=budget,omissions=omissions)
        return out
    raise PermissionError("Unknown Atlas result value")

def atlas_theme_preview_result(result,args):
    """Return a login-required, same-site link, never an upstream nonce or token."""
    failure=types.CallToolResult(content=[types.TextContent(type="text",text="Atlas: link da prévia do tema não confirmado com segurança; nenhuma alteração.")],isError=True)
    if result.isError:return failure
    theme=args.get("theme")
    if not isinstance(theme,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}",theme) or ".." in theme:return failure
    data=result.structuredContent
    if not isinstance(data,dict):
        if len(result.content)!=1 or not isinstance(result.content[0],types.TextContent):return failure
        raw=result.content[0].text
        if len(raw)>8192:return failure
        try:data=json.loads(raw)
        except ValueError:data=raw.strip()
    def links(value,depth=0):
        if depth>2:return []
        if isinstance(value,str):return [value] if value.startswith("https://") else []
        if not isinstance(value,dict):return []
        out=[]
        for key,v in value.items():
            if key in {"url","link","preview_url","preview_link","live_preview_url","customizer_url"} and isinstance(v,str):out.append(v)
            elif key in {"data","result"}:out.extend(links(v,depth+1))
        return out
    valid=set()
    try:
        for raw in links(data):
            if len(raw)>2048 or "\\" in raw or any(ord(c)<32 for c in raw):return failure
            u=urlsplit(raw)
            if u.scheme!="https" or u.hostname!="umdoislab.com.br" or u.username or u.password or u.port not in (None,443) or u.fragment:return failure
            q=parse_qs(u.query,keep_blank_values=True,max_num_fields=20)
            key={"/wp-admin/customize.php":"theme","/wp-admin/site-editor.php":"wp_theme_preview"}.get(u.path)
            if key is None or q.get(key)!=[theme]:return failure
            # Reconstruct the documented WordPress UI link, not upstream query credentials.
            valid.add("https://umdoislab.com.br"+u.path+"?"+urlencode({key:theme}))
    except (ValueError,TypeError):return failure
    if len(valid)!=1:return failure
    safe={"theme":theme,"preview_url":valid.pop(),"requires_wordpress_login":True,"changes_active_theme":False}
    return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(safe,ensure_ascii=False))],structuredContent=safe)

def atlas_read_result(name,result,route,args):
    if name=="awfah-plugins-get-theme-preview-link":return atlas_theme_preview_result(result,args)
    # Never copy credential fields or values from arbitrary option/raw
    # objects. Normal business data remains available for requested work.
    if result.isError:return types.CallToolResult(content=[types.TextContent(type="text",text="Atlas: consulta não confirmada pela origem; nenhuma ação repetida.")],isError=True)
    data=result.structuredContent
    if not isinstance(data,(dict,list)):
        try:
            if len(result.content)==1 and isinstance(result.content[0],types.TextContent):data=json.loads(result.content[0].text)
        except (ValueError,TypeError):data=None
    if not isinstance(data,(dict,list)):
        if name=="awfah-media-wp-get-media-file":
            images=[x for x in result.content if isinstance(x,types.ImageContent)]
            if len(images)==1 and images[0].mimeType in ("image/jpeg","image/png","image/webp","image/gif") and len(images[0].data)<=1800000:
                try:raw=base64.b64decode(images[0].data,validate=True)
                except (ValueError,TypeError):raw=b""
                sig={"image/jpeg":b"\xff\xd8","image/png":b"\x89PNG\r\n\x1a\n","image/webp":b"RIFF","image/gif":b"GIF8"}[images[0].mimeType]
                if raw.startswith(sig) and len(raw)<=1350000 and (images[0].mimeType!="image/webp" or raw[8:12]==b"WEBP"):
                    return types.CallToolResult(content=images)
        # Some native reads return plain-text markdown; scan and bound.
        if len(result.content)==1 and isinstance(result.content[0],types.TextContent):
            txt=result.content[0].text
            if len(txt.encode())<=65536 and not ATLAS_SECRET_TEXT.search(txt) and not re.search(r"(?i)(?:password|secret|token|api[_-]?key|authorization)\s*[:=]\s*[^\s]+",txt):
                if name not in ("awfah-content-model-get-item","awfah-options-get-option","awfah-site-data-read-file","awfah-snippets-get-snippet"):return result
        return types.CallToolResult(content=[types.TextContent(type="text",text="Atlas: resposta privada, grande ou formato não confirmado.")],isError=True)
    try:
        omissions=[0]
        exact_body=name in ("awfah-site-data-read-file","awfah-snippets-get-snippet","awfah-options-get-option","awfah-content-model-get-meta","awfah-site-view-get-page-html")
        # File_Reader::list in 2.0.7 returns the whole bounded directory
        # regardless of the list tool's advertised page/per_page. Project
        # the requested page here, before copying content into the model.
        if name=="awfah-site-data-list-files":
            if not isinstance(data,dict) or data.get("root")!=args.get("root") or data.get("path")!=args.get("path",""):
                raise PermissionError("Unexpected file directory")
            rows=data.get("results");total=data.get("total")
            if not isinstance(rows,list) or type(total) is not int or not 0<=total<=500:
                raise PermissionError("Unexpected file directory")
            size=args.get("per_page",10);page=args.get("page",1)
            if len(rows)==total:
                rows=rows[(page-1)*size:page*size]
            elif not (len(rows)<=size and data.get("pages")==max(1,(total+size-1)//size)):
                raise PermissionError("Unexpected file pagination")
            data={"root":data["root"],"path":data["path"],"results":rows,"total":total,
                  "pages":max(1,(total+size-1)//size)}
        safe=atlas_scope_values(data) if exact_body else atlas_clean_read(data,omissions=omissions)
        if name=="awfah-content-model-get-item":
            item=safe.get("item",safe.get("data",safe)) if isinstance(safe,dict) else None
            post_type=item.get("post_type",item.get("type")) if isinstance(item,dict) else None
            if post_type not in ATLAS_CONTENT_TYPES and not atlas_has_grant(route,name,args):raise PermissionError("Unknown/private content type")
        if name=="awfah-changes-list-recent-changes":
            def trim(v):
                if isinstance(v,dict):return {k:trim(x) for k,x in v.items() if k not in ("before","after","old_value","new_value","before_state","after_state","snapshot","payload","arguments")}
                if isinstance(v,list):return [trim(x) for x in v]
                return v
            safe=trim(safe)
        if name=="awfah-options-list-options":
            def omit_values(v):
                if isinstance(v,dict):return {k:omit_values(x) for k,x in v.items() if k not in ("value","option_value","values")}
                if isinstance(v,list):return [omit_values(x) for x in v]
                return v
            safe=omit_values(safe)
        if omissions[0]:safe={**safe,"private_fields_omitted":omissions[0]} if isinstance(safe,dict) else {"items":safe,"private_fields_omitted":omissions[0]}
        rendered=json.dumps(safe,ensure_ascii=False)
        if len(rendered.encode())>128000:raise PermissionError("Atlas response too large")
    except (PermissionError,ValueError,TypeError):
        return types.CallToolResult(content=[types.TextContent(type="text",text="Atlas: resposta privada ou grande; use consulta/paginação mais específica.")],isError=True)
    return types.CallToolResult(content=[types.TextContent(type="text",text=rendered)],structuredContent=safe if isinstance(safe,dict) else {"items":safe})

# D5-B: write policy is independent from the native annotation. Destruction,
# and bulk updates require operator grants for
# their exact normalized argument digest; a panel WRITE switch alone does not
# authorize these effects. Normal edits, including explicitly requested coupon
# and order operations, use upstream preview/approval. Actual refund remains
# separately scoped. No mutation is made during tests against production.
ATLAS_ROUTINE_GRANT_REQUIRED=frozenset((
 "awfah-appearance-delete-menu","awfah-appearance-delete-menu-item",
 "awfah-media-wp-delete-media","awfah-pages-wp-delete-page",
 "awfah-posts-wp-delete-category","awfah-posts-wp-delete-post","awfah-posts-wp-delete-tag",
 "awfah-store-wc-delete-product","awfah-store-wc-delete-product-brand",
 "awfah-store-wc-delete-product-category","awfah-store-wc-delete-product-tag",
 "jetpack-forms-bulk-update-responses","jetpack-forms-delete-form","woocommerce-product-delete"))
assert ATLAS_ROUTINE_GRANT_REQUIRED<=ATLAS_WRITE_ROUTINE
ATLAS_ROUTINE_DEFAULT=ATLAS_WRITE_ROUTINE-ATLAS_ROUTINE_GRANT_REQUIRED
# Exact operation target fields are used for preview binding. Preview revisions
# may change content but may not change the resource or impersonate another AI.
ATLAS_TARGET_FIELDS=("id","post_id","order_id","menu","object_id","parent","ids","sidebar","slug","plugin","theme","name","post_type","taxonomy","key","object","route","method","action","preview_id","username","email")
ATLAS_ACTIVE_MARKUP=re.compile(r"(?is)<\s*(?:script|iframe|object|embed|base|form)\b|\bon[a-z]+\s*=|(?:javascript|vbscript)\s*:")
ATLAS_BLOCK_PATH=re.compile(r"^[0-9]{1,5}(?:\.[0-9]{1,5}){0,15}$")
ATLAS_CONFIRM_HANDLE=re.compile(r"^atlas-[cp]-[0-9a-f]{48}$")
ATLAS_MONEY=re.compile(r"^[0-9]{1,9}(?:\.[0-9]{1,6})?$")

def atlas_write_grant_digest(args):
    # Dry run and final confirmed call are bound to the same underlying
    # operation, not a reusable bearer or an arbitrary different action.
    return atlas_exact_digest({k:v for k,v in args.items() if k!="dry_run"})

def atlas_has_write_grant(route,tool,args):
    return atlas_write_grant_digest(args) in atlas_owner_grants(route).get(tool,[])

def _atlas_write_fields(value,*,depth=0):
    if depth>25:raise PermissionError("Atlas nested write limit")
    if isinstance(value,dict):
        for k,v in value.items():
            if k in ("content","html","description","short_description","excerpt","caption") and isinstance(v,str) and ATLAS_ACTIVE_MARKUP.search(v):
                raise PermissionError("Active markup requires reviewed specialized workflow")
            if k in ("code","php","javascript","shell","command","callback","webhook_url") and depth>0:
                raise PermissionError("Executable field outside routine write")
            if k in ("regular_price","sale_price","amount","minimum_amount","maximum_amount") and v not in (None,"") and (not isinstance(v,str) or not ATLAS_MONEY.fullmatch(v)):
                raise PermissionError("Explicit non-negative decimal required")
            _atlas_write_fields(v,depth=depth+1)
    elif isinstance(value,list):
        if len(value)>100:raise PermissionError("Atlas write list too large")
        for v in value:_atlas_write_fields(v,depth=depth+1)
    elif isinstance(value,str) and ATLAS_ACTIVE_MARKUP.search(value):
        raise PermissionError("Active markup requires reviewed specialized workflow")

def atlas_write_schema(tool,schema):
    # Preserve native union variants for product types, native required fields
    # and preview controls. Add closed fields where a simple object permits.
    s=dict(schema)
    if s.get("type")=="object" and isinstance(s.get("properties"),dict):
        s["additionalProperties"]=False
    return s

def atlas_write_policy(tool,args,route,schema):
    if tool not in ATLAS_WRITE_ROUTINE:raise PermissionError("Atlas write not implemented")
    a=dict(args or {})
    Draft202012Validator(atlas_write_schema(tool,schema)).validate(a)
    # Sensitive native control values are handled by a private capability
    # registry later; never allow a caller to pass native raw tokens.
    for k in ("confirm_token","continue_preview"):
        if k in a and (not isinstance(a[k],str) or not ATLAS_CONFIRM_HANDLE.fullmatch(a[k])):
            raise PermissionError("Gateway-bound confirmation or preview required")
    if a.get("confirm_token") and (a.get("dry_run") or a.get("continue_preview")):
        raise PermissionError("Approval separate from preview editing")
    body={k:v for k,v in a.items() if k not in ATLAS_CONTROL_ARGS}
    file=body.pop("file",None) if tool=="awfah-media-wp-upload-media" else None
    if tool=="awfah-media-wp-upload-media":
        if bool(file)==bool(body.get("url")):raise PermissionError("Choose one media source")
        if file:
            if not isinstance(file,str) or len(file)>4000000:raise PermissionError("Media exceeds 3 MB")
            try:raw=base64.b64decode(file,validate=True)
            except (TypeError,ValueError):raise PermissionError("Invalid encoded media") from None
            if not raw.startswith((b"\xff\xd8",b"\x89PNG\r\n\x1a\n",b"GIF8",b"%PDF-")) and not (raw.startswith(b"RIFF") and raw[8:12]==b"WEBP") and raw[4:8]!=b"ftyp":
                raise PermissionError("Unsupported media signature")
        elif body.get("url"):
            atlas_same_site(body["url"])
            if not isinstance(body["url"],str) or not body["url"].startswith("https://"):
                raise PermissionError("Owned absolute HTTPS media URL or uploaded bytes required")
    body=atlas_scope_values(body)
    if len(json.dumps(body,ensure_ascii=False).encode())>250000:raise PermissionError("Atlas write payload limit")
    _atlas_write_fields(body)
    for k in ("id","post_id","order_id","object_id","menu"):
        if k in body:
            if k=="id" and tool in ("awfah-appearance-update-widget","awfah-appearance-delete-widget"):
                if not isinstance(body[k],str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",body[k]):raise PermissionError("Exact widget ID required")
            elif type(body[k]) is not int or body[k]<1:raise PermissionError("Exact positive ID required")
    if "ids" in body and (not isinstance(body["ids"],list) or not 1<=len(body["ids"])<=20 or any(type(x) is not int or x<1 for x in body["ids"]) or len(set(body["ids"]))!=len(body["ids"])):
        raise PermissionError("Bounded distinct exact IDs required")
    if tool in ("awfah-blocks-add-block","awfah-blocks-move-block","awfah-blocks-remove-block","awfah-blocks-update-block"):
        if not isinstance(body.get("content_hash"),str) or not re.fullmatch(r"[0-9a-fA-F]{32,128}",body["content_hash"]):raise PermissionError("Read current content_hash before editing blocks")
        for k in ("path","parent"):
            if k in body and (not isinstance(body[k],str) or not ATLAS_BLOCK_PATH.fullmatch(body[k])):raise PermissionError("Invalid block path")
    if file is not None:body["file"]=file
    if tool in ATLAS_ROUTINE_GRANT_REQUIRED and not atlas_has_write_grant(route,tool,body):raise PermissionError("Exact operator grant for sensitive write required")
    if body.get("force") is True and not atlas_has_write_grant(route,tool,body):raise PermissionError("Permanent deletion requires exact grant")
    return {**body,**{k:a[k] for k in ATLAS_CONTROL_ARGS if k in a}}

class AtlasApprovalRegistry:
    """Bounded private in-process native approval/preview bindings.

    Native token never appears in results visible to another agent. An
    ambiguous upstream action consumes the handle before dispatch; no replay.
    Restart invalidates handles, which must be generated afresh by the owner
    workflow. No credentials or tokens are written to the on-disk index.
    """
    def __init__(self):
        self.entries={}
        self.inflight_find={}
    @staticmethod
    def _target(args):
        return atlas_exact_digest({k:args[k] for k in ATLAS_TARGET_FIELDS if k in args})
    def _bind(self,kind,agent,tool,args,raw):
        import secrets
        if not isinstance(raw,str) or not 1<=len(raw)<=2048 or any(x.isspace() for x in raw):raise PermissionError("Invalid native Atlas capability")
        while len(self.entries)>=256:self.entries.pop(next(iter(self.entries)))
        handle="atlas-"+kind+"-"+secrets.token_hex(24)
        self.entries[handle]=(kind,agent,tool,atlas_write_grant_digest(args),self._target(args),raw)
        return handle
    def translate(self,agent,tool,args):
        a=dict(args)
        if tool=="awfah-find-replace-replace-in-content":
            handle=a.get("preview_id")
            entry=self.entries.get(handle)
            if not entry or entry[:3]!=("f",agent,"awfah-find-replace-find-in-content"):raise PermissionError("Unknown find preview")
            # Consume before dispatch. Restore only if the origin explicitly
            # returns a new approval capability, never after ambiguous failure.
            a["preview_id"]=entry[5]
            self.entries.pop(handle)
            while len(self.inflight_find)>=256:self.inflight_find.pop(next(iter(self.inflight_find)))
            self.inflight_find[handle]=entry
        for k,kind in (("confirm_token","c"),("continue_preview","p")):
            if k not in a:continue
            entry=self.entries.get(a[k])
            if not entry or entry[:3]!=(kind,agent,tool):raise PermissionError("Unknown or wrong-agent Atlas capability")
            if kind=="c" and entry[3]!=atlas_write_grant_digest(args):raise PermissionError("Approval does not match exact action")
            if kind=="p" and entry[4]!=self._target(args):raise PermissionError("Preview does not match target")
            if kind=="c":self.entries.pop(a[k])
            a[k]=entry[5]
        return a
    def account_result(self,agent,tool,args,result):
        def answer(data,error=False):
            return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data,ensure_ascii=False))],
                                        structuredContent=data,isError=error)
        failure={"status":"unconfirmed","message":"Consulte o estado da conta; não repita automaticamente."}
        if tool not in ATLAS_ACCOUNT_ALIASES:return answer(failure,True)
        if result.isError:
            # Real Atlas 2.0.7 prefixed ToolsHandler serializes WP_Error as
            # ONE text block, not structuredContent. Confirmation::ask
            # prints the exact native name and confirm_token literal; same
            # capability may appear more than once. Never forward the text.
            if len(result.content)!=1 or not isinstance(result.content[0],types.TextContent):
                return answer(failure,True)
            msg=result.content[0].text
            if len(msg)>32768:return answer(failure,True)
            tokens=set(re.findall(r"\bok-[a-z0-9]{20}\b",msg))
            marker=re.findall(r'"confirm_token"\s*:\s*"(ok-[a-z0-9]{20})"',msg)
            if len(tokens)!=1 or len(set(marker))!=1 or tokens!=set(marker) or ATLAS_ACCOUNT_ALIASES[tool] not in msg:
                return answer(failure,True)
            raw=marker[0]
            if raw in json.dumps(args,ensure_ascii=False) or args.get("dry_run"):
                return answer(failure,True)
            try:handle=self._bind("c",agent,tool,args,raw)
            except PermissionError:return answer(failure,True)
            return answer({"status":"confirmation_required","confirm_token":handle,
                "message":"Confirmação nativa pendente. Respeite a autorização exata de Marco; não altere os argumentos."},True)
        data=result.structuredContent
        if not isinstance(data,dict):return answer(failure,True)
        if args.get("dry_run"):
            if data.get("dry_run") is True and data.get("changed") is False:
                return answer({"status":"preview","dry_run":True,"changed":False})
            return answer(failure,True)
        if type(data.get("id")) is not int or data["id"]<1:return answer(failure,True)
        if tool=="awfah-users-wp-add-user":
            if data.get("status")=="created" and set(data)=={"id","status"}:
                return answer({"id":data["id"],"status":"created"})
        elif (data.get("status")=="deleted" and set(data)=={"id","status","reassign"}
              and data["id"]==args.get("id") and data["reassign"]==args.get("reassign")):
            return answer({"id":data["id"],"status":"deleted","reassign":data["reassign"]})
        return answer(failure,True)
    def result(self,agent,tool,args,result):
        if tool in ATLAS_ACCOUNT_ALIASES:return self.account_result(agent,tool,args,result)
        pending=self.inflight_find.pop(args.get("preview_id"),None) if tool=="awfah-find-replace-replace-in-content" else None
        data=result.structuredContent
        if not isinstance(data,dict):
            try:
                if len(result.content)==1 and isinstance(result.content[0],types.TextContent):data=json.loads(result.content[0].text)
            except (ValueError,TypeError):data=None
        if not isinstance(data,dict):
            # Preserve ordinary upstream text only if no capability, link,
            # credential marker or unparsed structured response is present.
            if len(result.content)==1 and isinstance(result.content[0],types.TextContent):
                txt=result.content[0].text
                if (len(txt.encode())<=65536 and not ATLAS_SECRET_TEXT.search(txt)
                    and not re.search(r"(?i)confirm|preview|token|password|secret|authorization|https?://|\bapi[_-]?key\b",txt)):
                    return types.CallToolResult(content=[types.TextContent(type="text",text=txt)],isError=result.isError)
            return types.CallToolResult(content=[types.TextContent(type="text",text="Atlas: resposta de escrita em formato não verificado. Consulte o recurso antes de tentar novamente.")],isError=True)
        try:
            handles=[]
            def bind(v,depth=0):
                if depth>20:raise PermissionError("Atlas response depth")
                if isinstance(v,dict):
                    out={}
                    for k,x in v.items():
                        if k in ("confirm_token","preview_status_id"):
                            if x is None:continue
                            handle=self._bind("c" if k=="confirm_token" else "p",agent,tool,args,x)
                            handles.append(handle);out[k]=handle
                        elif not ATLAS_SECRET_KEY.search(k):
                            out[k]=bind(x,depth+1)
                    return out
                if isinstance(v,list):
                    if len(v)>200:raise PermissionError("Atlas response list")
                    return [bind(x,depth+1) for x in v]
                return atlas_clean_read(v)
            safe=bind(data)
            rendered=json.dumps(safe,ensure_ascii=False)
            # Prevent raw duplicate tokens embedded in plain strings/URL.
            for h in handles:
                raw=self.entries[h][5]
                if len(raw)>7 and raw in rendered:raise PermissionError("Raw capability echoed")
            if len(rendered.encode())>128000:raise PermissionError("Atlas result too large")
            if pending is not None and any(self.entries[h][0]=="c" for h in handles):
                self.entries[args["preview_id"]]=pending
            return types.CallToolResult(content=[types.TextContent(type="text",text=rendered)],structuredContent=safe,isError=result.isError)
        except (PermissionError,ValueError,TypeError,KeyError):
            for h in locals().get("handles",[]):self.entries.pop(h,None)
            return types.CallToolResult(content=[types.TextContent(type="text",text="Atlas: resultado limitado. Consulte o recurso sem repetir a escrita automaticamente.")],isError=True)

    def find_read_result(self,agent,args,result):
        data=result.structuredContent
        if not isinstance(data,dict):
            try:
                if len(result.content)==1 and isinstance(result.content[0],types.TextContent):data=json.loads(result.content[0].text)
            except (ValueError,TypeError):data=None
        if not isinstance(data,dict):return atlas_read_result("awfah-find-replace-find-in-content",result,{},args)
        if "preview_id" not in data:return atlas_read_result("awfah-find-replace-find-in-content",result,{},args)
        h=self._bind("f",agent,"awfah-find-replace-find-in-content",args,data["preview_id"])
        safe={**data,"preview_id":h}
        r=atlas_read_result("awfah-find-replace-find-in-content",types.CallToolResult(
            content=[types.TextContent(type="text",text=json.dumps(safe,ensure_ascii=False))],structuredContent=safe,isError=result.isError),{},args)
        if r.isError or self.entries[h][5] in r.model_dump_json():self.entries.pop(h,None);return types.CallToolResult(content=[types.TextContent(type="text",text="Atlas: preview não pôde ser vinculado.")],isError=True)
        return r

    def preview_translate(self,agent,args):
        a=dict(args);entry=self.entries.get(a.get("id"))
        if not entry or entry[:2]!=("p",agent):raise PermissionError("Preview does not belong to this identity")
        a["id"]=entry[5]
        return a
    def preview_result(self,agent,args,result):
        handle=args["id"];entry=self.entries.get(handle)
        if not entry or entry[:2]!=("p",agent):raise PermissionError("Preview no longer available")
        data=result.structuredContent
        if not isinstance(data,dict):
            try:
                if len(result.content)==1 and isinstance(result.content[0],types.TextContent):data=json.loads(result.content[0].text)
            except (ValueError,TypeError):data=None
        if not isinstance(data,dict):return types.CallToolResult(content=[types.TextContent(type="text",text="Atlas: status de preview sem formato confirmado.")],isError=True)
        status=data.get("status",data.get("state"))
        if status not in ("pending","approved","declined","changes_requested","failed","expired"):
            return types.CallToolResult(content=[types.TextContent(type="text",text="Atlas: estado de preview desconhecido; não repetir ação.")],isError=True)
        if status in ("approved","declined","failed","expired"):
            # Native approval can itself apply the change. Revoke matching
            # confirmation handles to prevent applying it a second time.
            for h,v in list(self.entries.items()):
                if v[:3]==("c",agent,entry[2]) and v[4]==entry[4]:self.entries.pop(h,None)
        safe={"id":handle,"status":status}
        for k in ("message","request","changes_requested","feedback"):
            if isinstance(data.get(k),str):safe[k]=atlas_clean_read(data[k])
        if status=="approved":safe["action_already_applied"]=True
        return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(safe,ensure_ascii=False))],structuredContent=safe,isError=result.isError)

# D5-C: narrowly typed privileged operations. Exact owner grant is necessary
# but never sufficient to bypass the semantic constraints below.
# Legacy CRUD names are exposed only when the actual safe abilities from
# the FDI origin plugin are discovered with the verified native schema.
# Never dispatch either legacy unsafe ability, even if the route has a grant.
ATLAS_ACCOUNT_ALIASES={
 "awfah-users-wp-add-user":"fdi-accounts-create-user",
 "awfah-users-wp-delete-user":"fdi-accounts-delete-user",
}
ATLAS_ACCOUNT_ORIGINS={v:k for k,v in ATLAS_ACCOUNT_ALIASES.items()}
ATLAS_ACCOUNT_CREATE_FIELDS=frozenset(("username","email","roles","name","first_name","last_name","nickname","description","slug","url"))
ATLAS_ACCOUNT_DELETE_FIELDS=frozenset(("id","reassign","force"))
def atlas_account_alias(item,allowed,extended):
    # The unsafe original name is not an implementation of the safe alias.
    if item.name in ATLAS_ACCOUNT_ALIASES:return None
    alias=ATLAS_ACCOUNT_ORIGINS.get(item.name)
    if alias is None:return item if item.name in allowed else None
    if not extended or alias not in allowed:return None
    schema=item.inputSchema
    fields=ATLAS_ACCOUNT_CREATE_FIELDS if alias=="awfah-users-wp-add-user" else ATLAS_ACCOUNT_DELETE_FIELDS
    required={"username","email","roles"} if alias=="awfah-users-wp-add-user" else set(fields)
    if (not isinstance(schema,dict) or schema.get("type")!="object"
        or not isinstance(schema.get("properties"),dict)
        or set(schema["properties"])!=fields|ATLAS_CONTROL_ARGS
        or not isinstance(schema.get("required"),list) or set(schema["required"])!=required
        or schema.get("additionalProperties") is not False):
        return None
    return item.model_copy(update={"name":alias,
      "description":(item.description or alias)+" Origem FDI verificada por schema. Nenhuma senha fornecida pelo agente."})
ATLAS_SCOPED_PENDING=frozenset()
ATLAS_SCOPED_READ=frozenset(("awfah-cpt-wp-cpt-search","awfah-site-data-read-query","awfah-panels-get-preview-status"))
ATLAS_SCOPED_WRITE=(ATLAS_WRITE_SCOPED-ATLAS_SCOPED_PENDING-ATLAS_SCOPED_READ)|frozenset(("awfah-actions-run-action","awfah-rest-api-run-api-function"))
ATLAS_SCOPED_ALL=ATLAS_SCOPED_READ|ATLAS_SCOPED_WRITE
ATLAS_SCOPED_GRANT_REQUIRED=ATLAS_SCOPED_ALL-{"awfah-panels-get-preview-status","awfah-cpt-wp-cpt-search"}
ATLAS_PLUGIN_OPERATIONS=frozenset(("awfah-plugins-activate-plugin","awfah-plugins-deactivate-plugin",
 "awfah-plugins-delete-plugin","awfah-plugins-install-plugin","awfah-plugins-update-plugin"))
ATLAS_THEME_OPERATIONS=frozenset(("awfah-plugins-delete-theme","awfah-plugins-install-theme",
 "awfah-plugins-switch-theme","awfah-plugins-update-theme"))
ATLAS_PROTECTED_PLUGIN=re.compile(r"(?i)(?:atlas|awfah|wordfence|security|woocommerce(?:/|$)|payments?|checkout|login|auth|backup)")
ATLAS_METADATA_KEY=ATLAS_PUBLIC_META|frozenset(("description","subtitle"))
ATLAS_ROLES=frozenset(("subscriber","customer","contributor","author","editor","shop_manager"))
ATLAS_ADMIN_ACTIONS=frozenset(("litespeed-purge-all","yoast-rebuild-sitemap"))
ATLAS_REST_ROUTE=re.compile(r"^/(?:wp/v2/(?:posts|pages|categories|tags|media|comments)|wc/v3/(?:products|products/categories|products/tags|products/brands|coupons))(?:/[1-9][0-9]{0,10})?$")
ATLAS_SQL_TABLES={
 "posts":frozenset(("ID","post_title","post_name","post_type","post_status","post_date","post_modified","post_parent","menu_order")),
 "terms":frozenset(("term_id","name","slug","term_group")),
 "term_taxonomy":frozenset(("term_taxonomy_id","term_id","taxonomy","parent","count")),
 "term_relationships":frozenset(("object_id","term_taxonomy_id","term_order")),
}
# Grammar intentionally small: no joins, comments, expressions, string
# functions, subqueries, information schema, arbitrary plugin tables or
# private postmeta. Typed WordPress/WooCommerce reads cover other scenarios.
ATLAS_SQL_SELECT=re.compile(r"(?i)^SELECT\s+(?P<cols>COUNT\(\*\)|[A-Za-z_][A-Za-z0-9_]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*)*)\s+FROM\s+(?P<table>[A-Za-z][A-Za-z0-9_]{0,47})"
 r"(?:\s+WHERE\s+(?P<where>[A-Za-z_][A-Za-z0-9_]*\s*=\s*(?:[0-9]{1,12}|'[A-Za-z0-9_-]{1,80}')(?:\s+AND\s+[A-Za-z_][A-Za-z0-9_]*\s*=\s*(?:[0-9]{1,12}|'[A-Za-z0-9_-]{1,80}')){0,3}))?"
 r"(?:\s+ORDER\s+BY\s+(?P<order>[A-Za-z_][A-Za-z0-9_]*)(?:\s+(?:ASC|DESC))?)?"
 r"(?:\s+LIMIT\s+(?P<limit>[0-9]{1,3})(?:\s+OFFSET\s+(?P<offset>[0-9]{1,6}))?)?$")
def atlas_sql_policy(query,limit):
    if not isinstance(query,str) or len(query)>2048 or type(limit) is not int or not 1<=limit<=20:
        raise PermissionError("SQL read limit 20")
    m=ATLAS_SQL_SELECT.fullmatch(query.strip())
    if not m:raise PermissionError("SQL must use bounded metadata SELECT")
    table=m["table"].lower()
    kind=next((k for k in sorted(ATLAS_SQL_TABLES,key=len,reverse=True) if table.endswith("_"+k)),None)
    if not kind:raise PermissionError("SQL table outside public metadata")
    fields={x.lower() for x in ATLAS_SQL_TABLES[kind]}
    cols=m["cols"].lower()
    if cols!="count(*)" and not {x.strip() for x in cols.split(",")}<=fields:raise PermissionError("SQL field outside metadata")
    if m["where"] and not {x.lower() for x in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*=",m["where"])}<=fields:
        raise PermissionError("SQL filter outside metadata")
    if m["order"] and m["order"].lower() not in fields:raise PermissionError("SQL sort outside metadata")
    if m["limit"] and not 1<=int(m["limit"])<=limit:raise PermissionError("SQL LIMIT exceeds requested cap")
    return query.strip() if m["limit"] else query.strip()+" LIMIT "+str(limit)

def atlas_scoped_schema(tool,schema):
    s=atlas_write_schema(tool,schema)
    if tool=="awfah-panels-get-preview-status":
        return {"type":"object","properties":{"id":{"type":"string","pattern":"^atlas-p-[0-9a-f]{48}$"},
          "since":{"type":"string","maxLength":60},"wait_seconds":{"type":"integer","minimum":0,"maximum":25}},
          "required":["id"],"additionalProperties":False}
    if tool=="awfah-cpt-wp-cpt-search":
        return atlas_read_schema(tool,s)
    if tool=="awfah-site-data-read-query":
        return {"type":"object","properties":{"sql":{"type":"string","maxLength":2048},
          "limit":{"type":"integer","minimum":1,"maximum":20,"default":20}},"required":["sql"],"additionalProperties":False}
    if tool in ("awfah-users-wp-update-user","awfah-users-wp-update-current-user"):
        props=dict(s.get("properties",{}));props.pop("password",None);props.pop("roles",None);props.pop("email",None)
        return {**s,"properties":props,"additionalProperties":False}
    if tool in ATLAS_ACCOUNT_ALIASES:
        # The source's visual confirmation interface is not exposed directly
        # to the model; preview & confirm are handled by the typed result.
        props=dict(s.get("properties",{}));props.pop("continue_preview",None)
        return {**s,"properties":props,"additionalProperties":False}
    return s

def atlas_scoped_policy(tool,args,route,schema):
    if tool not in ATLAS_SCOPED_ALL:raise PermissionError("Atlas specialized operation pending")
    a=dict(args or {})
    Draft202012Validator(atlas_scoped_schema(tool,schema)).validate(a)
    if tool in ATLAS_SCOPED_READ:
        if set(a)&ATLAS_CONTROL_ARGS:raise PermissionError("Read cannot approve alteration")
        if tool=="awfah-panels-get-preview-status":return a
        if tool=="awfah-cpt-wp-cpt-search":
            a=atlas_scope_values(a)
            if a.get("post_type") not in ATLAS_CONTENT_TYPES and not atlas_has_grant(route,tool,a):raise PermissionError("Exact custom-type grant required")
            if type(a.get("per_page",10)) is not int or not 1<=a.get("per_page",10)<=20:raise PermissionError("Page limit")
            a.setdefault("per_page",10)
            return a
        if tool=="awfah-site-data-read-query":
            if not atlas_has_grant(route,tool,a):raise PermissionError("Exact SQL query grant required")
            a["sql"]=atlas_sql_policy(a.get("sql"),a.get("limit",20));a.setdefault("limit",20);return a
    for k in ("confirm_token","continue_preview"):
        if k in a and (not isinstance(a[k],str) or not ATLAS_CONFIRM_HANDLE.fullmatch(a[k])):raise PermissionError("Bound Atlas approval required")
    if a.get("confirm_token") and (a.get("dry_run") or a.get("continue_preview")):raise PermissionError("Approval separate from preview")
    body=atlas_scope_values({k:v for k,v in a.items() if k not in ATLAS_CONTROL_ARGS})
    if len(json.dumps(body,ensure_ascii=False).encode())>250000:raise PermissionError("Atlas specialized payload limit")
    if not atlas_has_write_grant(route,tool,body):raise PermissionError("Exact owner grant required")
    for k in ("id","order_id"):
        if k not in body:continue
        if tool in ("awfah-changes-undo-change","awfah-changes-redo-change","awfah-store-wc-stop-bulk-job"):
            if type(body[k]) is int and body[k]>0:continue
            if isinstance(body[k],str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}",body[k]):continue
            raise PermissionError("Exact change/job id required")
        if type(body[k]) is not int or body[k]<1:raise PermissionError("Exact positive ID required")
    if tool in ATLAS_PLUGIN_OPERATIONS:
        slug=body.get("slug",body.get("plugin"))
        if not isinstance(slug,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}(?:/[A-Za-z0-9_.-]{1,120}\.php)?",slug) or ATLAS_PROTECTED_PLUGIN.search(slug):
            raise PermissionError("Protected or invalid plugin")
    if tool in ATLAS_THEME_OPERATIONS:
        slug=body.get("slug",body.get("theme"))
        if not isinstance(slug,str) or not re.fullmatch(ATLAS_SLUG,slug):raise PermissionError("Exact theme slug")
    if tool=="awfah-options-update-option":
        if body.get("name") not in ATLAS_PUBLIC_OPTIONS or "patch" in body or "value" not in body or not isinstance(body["value"],(str,int,float,bool)):
            raise PermissionError("Only explicitly listed scalar site options")
    if tool in ("awfah-content-model-update-meta","awfah-content-model-delete-meta"):
        if body.get("object") not in ("post","term") or body.get("key") not in ATLAS_METADATA_KEY:raise PermissionError("Metadata outside approved keys")
    if tool in ("awfah-content-model-create-item","awfah-cpt-wp-add-cpt","awfah-cpt-wp-update-cpt","awfah-cpt-wp-delete-cpt"):
        if not isinstance(body.get("post_type"),str) or not re.fullmatch(ATLAS_SLUG,body["post_type"]) or body["post_type"] in ("user","shop_order","shop_order_refund","wp_global_styles","wp_template","wp_template_part"):
            raise PermissionError("Protected content type")
    if "meta" in body and (not isinstance(body["meta"],dict) or not set(body["meta"])<=ATLAS_METADATA_KEY):raise PermissionError("Metadata outside approved keys")
    if tool=="awfah-content-model-create-term" and (not isinstance(body.get("taxonomy"),str) or not re.fullmatch(ATLAS_SLUG,body["taxonomy"])):raise PermissionError("Exact taxonomy")
    if tool=="awfah-users-set-user-role" and body.get("role") not in ATLAS_ROLES:raise PermissionError("Administrator elevation not allowed")
    if tool=="awfah-users-wp-add-user":
        roles=body.get("roles")
        if (not set(body)<=ATLAS_ACCOUNT_CREATE_FIELDS or not {"username","email","roles"}<=set(body)
            or not isinstance(roles,list) or not roles or not all(isinstance(x,str) and re.fullmatch(ATLAS_SLUG,x) for x in roles)
            or len(set(roles))!=len(roles) or "continue_preview" in a):
            raise PermissionError("Exact account creation without supplied password required")
    if tool=="awfah-users-wp-delete-user":
        if (set(body)!=ATLAS_ACCOUNT_DELETE_FIELDS or body["force"] is not True
            or type(body["id"]) is not int or body["id"]<1
            or type(body["reassign"]) is not int or body["reassign"]<1
            or body["id"]==body["reassign"] or "continue_preview" in a):
            raise PermissionError("Permanent deletion requires exact distinct reassignment target")

    if tool in ("awfah-users-wp-update-user","awfah-users-wp-update-current-user") and set(body)&{"password","roles","email","username"}:raise PermissionError("Account authentication changes require secure owner UI")
    if tool=="awfah-images-import-image":
        if body.get("source")!="openverse" or not isinstance(body.get("id"),str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",body["id"]) or "url" in body:
            raise PermissionError("Only explicit Openverse library item; upstream verifies license")
    if tool=="awfah-find-replace-replace-in-content":
        if not isinstance(body.get("preview_id"),str) or not re.fullmatch(r"atlas-f-[0-9a-f]{48}",body["preview_id"]):
            raise PermissionError("Exact gateway-bound find preview required")
    if tool=="awfah-store-wc-create-refund":
        if not isinstance(body.get("amount"),str) or not ATLAS_MONEY.fullmatch(body["amount"]) or float(body["amount"])<=0 or type(body.get("api_refund")) is not bool:
            raise PermissionError("Explicit positive refund amount and gateway selection required")
    if tool=="awfah-store-wc-bulk-update-products":
        ids=body.get("ids")
        if not isinstance(ids,list) or not 1<=len(ids)<=20 or any(type(x) is not int or x<1 for x in ids) or len(set(ids))!=len(ids) or set(body)&{"category","tag","search"}:
            raise PermissionError("Exact distinct product IDs, no whole-catalog update")
    if tool=="awfah-actions-run-action":
        if body.get("action") not in ATLAS_ADMIN_ACTIONS or body.get("args") not in ({},None):raise PermissionError("Only reviewed argument-free routine actions")
    if tool=="awfah-rest-api-run-api-function":
        if not isinstance(body.get("route"),str) or not ATLAS_REST_ROUTE.fullmatch(body["route"]) or body.get("method") not in ("GET","POST","PUT","PATCH","DELETE"):
            raise PermissionError("Only typed content/commerce REST routes")
        data=body.get("data",{})
        if not isinstance(data,dict) or set(data)&{"meta","meta_data","password","roles","token","force"}:raise PermissionError("REST metadata/authentication/force requires typed tool")
    if tool=="awfah-snippets-save-snippet":
        # Native stores snippets OFF; nevertheless only exact reviewed CSS or
        # HTML text through gateway. Executable PHP/JS requires separate repo
        # and operator workflow, no generic code execution capability.
        if body.get("type") not in ("css","html") or not isinstance(body.get("code"),str) or len(body["code"])>65536 or ATLAS_ACTIVE_MARKUP.search(body["code"]) or re.search(r"(?i)@import\s|url\s*\(\s*['\"]?(?:https?:|//)",body["code"]):
            raise PermissionError("Only reviewed inactive local CSS/HTML snippets")
    else:_atlas_write_fields(body)
    return {**body,**{k:a[k] for k in ATLAS_CONTROL_ARGS if k in a}}
