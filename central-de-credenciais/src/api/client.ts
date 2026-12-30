export type Project={id:string;name:string;domain:string;summary:string;repositories:unknown[]};
async function apiRequest<T>(url:string,init?:RequestInit):Promise<T>{
 const headers:Record<string,string>={Accept:"application/json"};
 if(init?.body)headers["Content-Type"]="application/json";
 const response=await fetch(new URL(url,document.baseURI),{...init,headers,cache:"no-store"});
 const data=await response.json();
 if(!response.ok)throw Object.assign(new Error(data.error?.message||"HTTP "+response.status),{code:data.error?.code,status:response.status,stage:data.error?.stage});
 return data as T;
}
export type CredentialType="password"|"api_token"|"api_key"|"ssh_key"|"certificate"|"license"|"database"|"totp"|"other";
export type CredentialStatus="active"|"rotating"|"compromised"|"revoked"|"unknown";
export type IssuanceGuidance={
 provider:string;credentialFormat:string;url:string;buttonLabel:string;
 summary:{account:string;permissions:string;validity:string};
 steps:string[];warnings:string[];docsUrl:string;prefilled:boolean;
};
export type CredentialRecord={
 id:string;name:string;type:CredentialType;credentialFormat:string;provider:string;service:string;purpose:string;account:string;scope:string;
 projectIds:string[];consumers:string[];environment:string;configLocation:string;vaultItemName:string;vaultItemId:string;
 vaultState:"not_stored"|"pending"|"stored"|"unconfirmed";vaultVersion:number;
 expiresAt:string;status:CredentialStatus;responsible:string;rotationMethod:string;revokeUrl:string;notes:string;
 issuanceUrl?:string;issuanceSteps?:string[];issuanceGuidance?:IssuanceGuidance|null;
 createdAt:string;updatedAt:string;
};
export type CredentialInput=Omit<CredentialRecord,"createdAt"|"updatedAt"|"vaultState"|"vaultVersion"|"issuanceGuidance">;
export type CredentialAuditEvent={id:string;credentialId:string;action:string;at:string;actor:string;previousHash:string;itemHash:string;hash:string};
export type OwnerInventoryStatus={state:"ready"|"blocked"|"unavailable"|"disabled";write_enabled:boolean;vault_state?:"locked"|"unlocked"|"not_initialized"|"unknown";risk_state?:string;code?:string;stage?:string;remoteStatus?:number};
export type OwnerInventoryItem={id:string;credential:string;label:string;state:string};
export type OpenBaoVerification={state:"verified"|"identity_missing"|"identity_invalid"|"configuration_missing"|"configuration_invalid"|"connection_failed";checkedAt:string;expiresAt?:string};
export type MetadataMcpStatus={mode:"qualification"|"active";configured:boolean;ready:boolean;connected:boolean;tunnelId:string;tunnelState:string;credentialState?:string;clientErrorCode?:string|null;tools:string[];universal?:{mode:"qualification"|"universal";configured:boolean;ready:boolean;connected:boolean;tunnelState:string;credentialState?:string;tools:string[]}};
export type CredentialCatalog={accessRequests?:AccessRequest[];metadataMcp?:MetadataMcpStatus;openBaoVerification?:OpenBaoVerification;items:CredentialRecord[];total:number;audit:CredentialAuditEvent[];integrity:"valid";adminEnabled?:boolean;externalProfilesEnabled?:boolean;ownerInventoryEnabled?:boolean;ownerInventoryStatus?:OwnerInventoryStatus;ownerInventoryItems?:OwnerInventoryItem[];centralMetadataWritesEnabled?:boolean;centralSecretWritesEnabled?:boolean};
export type ExternalProfileReceipt={
 profiles?:Array<{id:string;label:string;state:string}>;
 id?:string;
 state?:string;
};
export function applyExternalProfileOperation(input:Record<string,unknown>):Promise<ExternalProfileReceipt>{
 return apiRequest("api/v1/credentials/external-profiles",{method:"POST",body:JSON.stringify(input)});
}
export function getCredentialCatalog(projectId?:string):Promise<CredentialCatalog>{
 return apiRequest<CredentialCatalog>("api/v1/credentials"+(projectId?"?project="+encodeURIComponent(projectId):""));
}
export function storeCredential(input:CredentialInput,secret:string):Promise<{item:CredentialRecord;action:"created"|"updated";vault:{state:"stored";version:1}}>{
 return apiRequest("api/v1/credentials/store",{method:"POST",body:JSON.stringify({input,secret})});
}
export function saveCredential(input:CredentialInput):Promise<{item:CredentialRecord;action:"created"|"updated"}>{
 return apiRequest<{item:CredentialRecord;action:"created"|"updated"}>("api/v1/credentials",{method:"POST",body:JSON.stringify(input)});
}
export function deleteCredential(id:string):Promise<{id:string;state:"deleted"}>{
 return apiRequest("api/v1/credentials/delete",{method:"POST",body:JSON.stringify({id})});
}
export function setCredentialStatus(id:string,status:CredentialStatus):Promise<{item:CredentialRecord}>{
 return apiRequest<{item:CredentialRecord}>("api/v1/credentials/status",{method:"POST",body:JSON.stringify({id,status})});
}


export type OpenBaoClientIdentity={certificate:string;fingerprint:string;subject:string;expiresAt:string};
export function createOpenBaoClientIdentity():Promise<{identity:OpenBaoClientIdentity}>{
 return apiRequest("api/v1/openbao/identity",{method:"POST",body:"{}"});
}

export type OpenBaoConnectionConfiguration={configured:boolean;origin:string;serverFingerprint:string};
export function configureOpenBaoConnection(serverCertificate:string):Promise<OpenBaoConnectionConfiguration>{
 return apiRequest("api/v1/openbao/configure",{method:"POST",body:JSON.stringify({serverCertificate})});
}

export type AppAccess={
 id:string;label:string;audience:string;expires_at:number|null;
 state:"empty"|"stored"|"authorized"|"suspended"|"expired"|"unconfirmed"|"unavailable";
};
export type AppAccessSlot={profile:string;expires_at:number};
export type AppAccessCommand=
 |{operation:"access_list"}
 |{operation:"access_prepare";contract:{audience:string;consumer:string;credential:string;expires_at:number;fingerprint:string;label:string;purpose:string;scope:string[];service:string}}
 |{operation:"access_prepare_pair";binding:{fingerprint:string;repository_read:AppAccessSlot;projects:AppAccessSlot}}
 |{operation:"access_store";profile:string;value:string}
 |{operation:"access_authorize"|"access_suspend";profile:string};
export async function appAccessApi(input:AppAccessCommand):Promise<{profiles?:AppAccess[];writable?:boolean;prepared?:boolean;stored?:boolean;changed?:boolean}>{
 try{return await apiRequest("api/v1/consumer-access",{method:"POST",body:JSON.stringify(input)});}
 finally{if(input.operation==="access_store")input.value="";}
}

export type SharedContract={name:string;label:string;provider:string;scope:string[]};
export type SharedCredential=SharedContract&{version:number|null;source_id?:string;apps:Array<{app:string;active:boolean}>};
export type SharedCommand=
 |{operation:"shared_list"|"shared_sources"}
 |{operation:"shared_link";source_id:string;name:string;scope:string[]}
 |{operation:"shared_register";contract:SharedContract}
 |{operation:"shared_rotate";name:string;expected:number;value:string}
 |{operation:"shared_grant";name:string;app:string;fingerprint:string}
 |{operation:"shared_revoke";name:string;app:string};
export async function sharedCredentialApi(input:SharedCommand):Promise<{credentials?:SharedCredential[];source_mapping?:boolean;sources?:Array<{id:string;label:string}>;writable?:boolean;version?:number;prepared?:boolean;changed?:boolean}>{
 try{return await apiRequest("api/v1/shared-credentials",{method:"POST",body:JSON.stringify(input)});}
 finally{if(input.operation==="shared_rotate")input.value="";}
}

export type AccessRequest={
 id:string;action:"use"|"rotate"|"revoke";credential:string;consumer:string;purposes:string[];agents:string[];
 created:number;digest:string;needsValue:boolean;
 item:{id:string;name:string;provider:string;service:string;account:string;purpose:string;notes:string;expiresAt:string;guidance:IssuanceGuidance|null}|null;
};
export type AccessDecision={operation:"approve"|"deny";id:string;digest:string;secret?:string};
export async function decideAccessRequest(input:AccessDecision):Promise<{id:string;state:"approved"|"denied"}>{
 try{return await apiRequest("api/v1/access-requests",{method:"POST",body:JSON.stringify(input)});}
 finally{if(input.secret)input.secret="";}
}

export function authorizeRecordedCredential(access:{action:"use";credential:string;credentialId:string;consumer:string;purposes:string[];agents:string[]}):Promise<{changed:true}>{
 return apiRequest("api/v1/access-requests",{method:"POST",body:JSON.stringify({operation:"direct_use",access})});
}
export type DeliveryScope={consumer:string;credential:string;purpose:string};
export type DeliveryPermission=DeliveryScope&{actor:string};
export type DeliveryState={
 destinations:string[]; options:DeliveryScope[];
 permissions:Array<DeliveryPermission&{active:boolean;available:boolean}>;
 history:Array<DeliveryPermission&{id:string;state:"confirmed"|"refused"|"unconfirmed";created:number}>;
 writable:boolean; ready:boolean;
};

export function deliveryApi<T=DeliveryState>(input:{operation:"list"}|DeliveryPermission&{operation:"authorize"|"revoke"}):Promise<T>{
 return apiRequest("api/v1/credential-delivery",{method:"POST",body:JSON.stringify(input)});
}
