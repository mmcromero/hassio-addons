"""Exact discovery status for native Atlas names not available to this agent.

This is guidance, not an executable replacement or a permission grant.
Alternatives are intersected with the current authenticated catalog.
"""
from atlas_policy import ATLAS_NATIVE

ALTERNATIVES={
 'awfah-content-analyze-post':(('awfah-posts-wp-get-post',),'Ler o post e analisar no agente. Algoritmo externo não homologado.'),
 'awfah-content-focus-keywords':(('awfah-posts-wp-get-post',),'Propor palavras-chave no agente; sem dados de volume ou ranking.'),
 'awfah-content-generate-alt-text':(('awfah-media-wp-get-media-file','awfah-media-wp-update-media'), 'Usar imagem real com agente visual; atualizar somente quando autorizado.'),
 'awfah-content-generate-content':(('awfah-posts-wp-get-post','awfah-posts-wp-add-post','awfah-posts-wp-update-post'),'Redigir no agente; salvar somente mediante autorização.'),
 'awfah-content-generate-excerpt':(('awfah-posts-wp-get-post','awfah-posts-wp-update-post'),'Resumir conteúdo real no agente; salvar quando autorizado.'),
 'awfah-content-generate-feature-image':(('awfah-media-wp-upload-media','awfah-posts-wp-update-post'),'Gerar imagem com capacidade autorizada do agente, sem contratar provedor; upload/vínculo sob autorização.'),
 'awfah-content-lsi-keywords':(('awfah-posts-wp-get-post',),'Sugerir termos relacionados sem inventar métricas SEO.'),
 'awfah-content-suggest-titles':(('awfah-posts-wp-get-post',),'Sugerir títulos no agente a partir de conteúdo real.'),
 'awfah-content-summarize':(('awfah-posts-wp-get-post',),'Resumir conteúdo real no agente.'),
 'awfah-panels-show-approval-panel':((), 'Interface nativa depende do cliente; apresentar a proposta e pedir autorização sem reutilizar confirmação.'),
 'awfah-panels-show-preview-panel':(('awfah-panels-get-preview-status',),'Consultar status da prévia vinculada à identidade; não reaplicar.'),
 'awfah-panels-show-upload-panel':(('awfah-media-wp-upload-media',),'Upload autorizado de arquivo ou URL legítima; painel visual depende do cliente.'),
 'awfah-users-wp-add-user':((), 'Habilidade segura FDI na origem validada em WordPress isolado; verificar instalação real, modo e concessão exata. Nunca usar a rota antiga com senha.'),
 'awfah-users-wp-delete-user':((), 'Habilidade segura FDI na origem validada em WordPress isolado; verificar instalação real, modo e concessão exata. Nunca usar a exclusão antiga sem reatribuição.'),
}
assert set(ALTERNATIVES)<=ATLAS_NATIVE

def exact_unavailable(query,items):
    # No capability disclosure to a principal with no available Atlas tools.
    if not items:return None
    q=query.strip().casefold()
    name=q.removeprefix('atlas.').removeprefix('atlas ')
    if name not in ATLAS_NATIVE or name in items:return None
    alternatives,hint=ALTERNATIVES.get(name,((), 'Não disponível no catálogo autorizado atual; verificar origem, modo e concessões aplicáveis.'))
    return {'tools':[], 'total':0,'next_after':None,'availability':{
        'name':'atlas.'+name,'status':'not_available',
        'alternatives':['atlas.'+n for n in alternatives if n in items],
        'note':hint}}
