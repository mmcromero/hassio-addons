export const OPENBAO_PANEL_PATH:string;
type VaultSummary={title:string;description:string;tone:"info"|"success"|"warning";showLink:boolean};
export function vaultSummary(inventory?:{vault_state?:string;write_enabled?:boolean},verification?:{state?:string},options?:{loading?:boolean;checked?:boolean;failed?:boolean}):VaultSummary;
