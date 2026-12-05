export function resolveWritePolicy(env={}) {
 const metadataWritesEnabled=env.CENTRAL_METADATA_WRITES_ENABLED==="true";
 const secretWritesEnabled=metadataWritesEnabled&&env.CENTRAL_SECRET_WRITES_ENABLED==="true";
 return {metadataWritesEnabled,secretWritesEnabled};
}
