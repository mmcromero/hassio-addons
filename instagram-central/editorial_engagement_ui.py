"""The owner-facing Engajamento page, inside the existing Central shell."""
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

import interface_ui


def render(cfg, posts):
    prefix = escape(cfg.get("account_path", ""), quote=True)
    options = []
    for post in posts:
        stamp = datetime.fromtimestamp(post.published_at, ZoneInfo("America/Sao_Paulo"))
        label = (post.label or post.format.title()) + " · " + stamp.strftime("%d/%m %H:%M")
        options.append(f'<option value="{escape(post.post_id, quote=True)}">{escape(label)}</option>')
    return ('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Engajamento | Central Instagram</title></head><body>'
            '<div class="engagement-shell">' + interface_ui.sidebar(cfg, active="engagement") +
            '<main class="main">' + interface_ui.header(cfg, "Engajamento") +
            f'<section class="engagement-panel" data-engagement data-endpoint="{prefix}/panel/insights/data">'
            '<h1>Engajamento</h1><p>Histórico da conta e das publicações desde 10 de dezembro de 2026.</p>'
            '<div class="engagement-controls"><label for="engagement-target">Acompanhar</label>'
            '<select id="engagement-target"><option value="">Conta inteira</option>' +
            "".join(options) + '</select>'
            '<button type="button" data-engagement-refresh aria-describedby="engagement-status" disabled>Atualizar agora</button></div>'
            '<p id="engagement-status" data-engagement-status data-state="working" role="status" aria-atomic="true">Lendo os dados salvos…</p>'
            '<p data-engagement-check></p><div class="engagement-post" data-engagement-post></div>'
            '<div class="engagement-grid" data-engagement-metrics></div>'
            '<div class="engagement-first-hour" id="primeira-hora" data-engagement-first-hour></div>'
            '<div class="engagement-breakdowns" data-engagement-breakdowns></div>'
            '<div class="engagement-demographics" data-engagement-demographics></div>'
            '<div class="engagement-readings" data-engagement-readings></div>'
            '<div data-engagement-source></div>'
            '</section></main></div></body></html>')
