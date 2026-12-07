export const OPENBAO_PANEL_PATH="/app/45c28620_openbao";

export function vaultSummary(inventory, verification, {loading=false, checked=false, failed=false}={}){
 if(loading||(!checked&&!failed))return {title:"Consultando o cofre",description:"Aguarde enquanto a Central verifica a conexão.",tone:"info",showLink:false};
 if(!failed&&verification?.state==="verified"){
  if(inventory?.vault_state==="locked")return {title:"Cofre bloqueado",description:"Abra o cofre e use o arquivo de recuperação original. Depois, volte à Central.",tone:"warning",showLink:true};
  if(inventory?.vault_state==="not_initialized")return {title:"Cofre ainda não configurado",description:"Abra o cofre para concluir a configuração inicial.",tone:"warning",showLink:true};
  if(inventory?.write_enabled===true)return {title:"Cofre disponível",description:"Você pode cadastrar e consultar credenciais aqui na Central.",tone:"success",showLink:false};
  if(inventory?.vault_state==="unlocked")return {title:"Cofre desbloqueado",description:"O cofre está aberto, mas o cadastro de segredos não está disponível. Confira os detalhes da conexão.",tone:"warning",showLink:false};
 }
 return {title:"Não foi possível confirmar o estado do cofre",description:"Abra o cofre para verificar o estado. Se ele já estiver aberto, confira os detalhes da conexão.",tone:"warning",showLink:true};
}
