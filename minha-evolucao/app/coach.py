"""Guia de exercícios local: imagem de capa estática e temporizador, sem vídeo."""
from html import escape

# Desenhos esquemáticos com duas posições. Não substituem avaliação individual.
# Dicas de execução em linguagem simples; evitar prescrever cargas ou amplitude fixa.
MOVEMENTS = {
    "Elevação pélvica": ("thrust", "Apoie a parte superior das costas em uma base estável e os pés no chão.",
        "Empurre o chão pelos pés e eleve o quadril de forma controlada.",
        "Evite arquear a lombar para ganhar altura."),
    "Ponte de glúteos": ("bridge", "Deite de costas com joelhos dobrados e pés apoiados.",
        "Eleve o quadril até alinhar ombros, quadris e joelhos sem desconforto.",
        "Não empurre pela região lombar ou pelo pescoço."),
    "Agachamento com apoio": ("squat", "Fique em pé, pés confortavelmente afastados e apoio firme ao lado.",
        "Leve o quadril para trás e dobre os joelhos na amplitude confortável.",
        "Evite deixar os joelhos colapsarem para dentro."),
    "Agachamento sumô com apoio": ("sumo", "Afaste os pés um pouco além dos ombros, sem forçar os quadris.",
        "Dobre os joelhos na direção dos pés e volte empurrando o chão.",
        "Não force a abertura dos pés ou a profundidade."),
    "Abdução de quadril com elástico": ("abduction", "Posicione o elástico conforme sua capacidade, com equilíbrio firme.",
        "Afaste uma perna de lado devagar, mantendo a pelve estável.",
        "Evite jogar o tronco para o lado ou usar impulso."),
    "Passos laterais com elástico": ("lateral", "Mantenha os pés paralelos e os joelhos levemente flexionados.",
        "Dê um passo lateral curto e aproxime a outra perna sem perder a tensão.",
        "Não arraste o corpo nem deixe os joelhos se fecharem."),
    "Abdução em pé com apoio": ("abduction", "Segure um apoio estável, corpo ereto e pés no chão.",
        "Afaste a perna para o lado sem rodar o quadril.",
        "Não incline o tronco para compensar."),
    "Extensão de quadril em quatro apoios": ("quadruped", "Apoie mãos sob ombros e joelhos sob quadris.",
        "Leve uma perna para trás com movimento pequeno e controlado.",
        "Não eleve demais a perna arqueando a lombar."),
    "Sentar e levantar da cadeira": ("chair", "Use uma cadeira firme, sem rodas, com pés apoiados.",
        "Incline o tronco suavemente, levante e volte a sentar com controle.",
        "Evite cair na cadeira ou perder apoio dos pés."),
    "Passada para trás com apoio": ("lunge", "Fique ao lado de apoio estável, com os pés sob o quadril.",
        "Dê um passo para trás e dobre os joelhos somente até onde estiver confortável.",
        "Evite perder o equilíbrio ou forçar a amplitude."),
}

# SVGs originais simplificados usados somente como imagem de capa estática.
# Vídeos e GIFs estão estacionados por decisão da proprietária; não animar.
# Cada path desenha tronco e membros em vista frontal/lateral, com marcação do solo.
POSES = {
 "thrust": (
    ('M58 84 L92 105 L123 110 L149 81 L169 120 M123 110 L106 120 M149 81 L145 120 M58 84 L52 98', (48,73)),
    ('M58 84 L92 73 L124 70 L149 81 L169 120 M124 70 L106 120 M149 81 L145 120 M58 84 L52 98', (48,73)),
    "Costas no banco", "Quadril elevado"),
 "bridge": (
    ('M44 98 L75 98 L118 103 L147 80 L169 112 M75 98 L71 117 M118 103 L103 116 M147 80 L150 112', (35,91)),
    ('M44 98 L75 98 L117 69 L147 79 L169 112 M75 98 L71 117 M117 69 L103 113 M147 79 L150 112', (35,91)),
    "Deitada · quadril baixo", "Elevar quadril"),
 "squat": (
    ('M100 47 L100 87 M100 59 L77 86 M100 59 L123 86 M100 87 L86 119 M100 87 L114 119', (100,32)),
    ('M107 58 L125 92 M107 70 L82 96 M107 70 L130 91 M125 92 L91 102 L88 119 M125 92 L154 102 L152 119', (107,43)),
    "Em pé", "Descer com controle"),
 "sumo": (
    ('M100 47 L100 87 M100 59 L77 86 M100 59 L123 86 M100 87 L66 119 M100 87 L140 119', (100,32)),
    ('M100 61 L100 96 M100 72 L77 88 M100 72 L123 88 M100 96 L58 101 L53 119 M100 96 L147 101 L152 119', (100,46)),
    "Pés afastados", "Agachar no conforto"),
 "abduction": (
    ('M96 45 L96 85 M96 57 L79 74 M96 57 L121 72 M96 85 L89 118 M96 85 L108 118 M121 72 L139 69', (96,30)),
    ('M96 45 L96 85 M96 57 L79 74 M96 57 L121 72 M96 85 L89 118 M96 85 L155 100 M121 72 L139 69', (96,30)),
    "Pés juntos", "Perna para o lado"),
 "lateral": (
    ('M90 48 L90 89 M90 60 L68 83 M90 60 L110 83 M90 89 L77 118 M90 89 L103 118', (90,32)),
    ('M108 51 L108 93 M108 62 L89 83 M108 62 L128 83 M108 93 L79 119 M108 93 L149 119', (108,35)),
    "Base estável", "Passo curto lateral"),
 "quadruped": (
    ('M73 66 L130 66 M81 67 L79 115 M130 66 L140 113 M120 66 L106 113 M73 67 L66 113', (59,59)),
    ('M73 66 L130 66 M81 67 L79 115 M130 66 L169 55 M120 66 L106 113 M73 67 L66 113', (59,59)),
    "Quatro apoios", "Perna para trás"),
 "chair": (
    ('M95 52 L95 89 M95 63 L76 84 M95 63 L112 84 M95 89 L83 119 M95 89 L107 119', (95,36)),
    ('M108 64 L131 94 M108 77 L87 98 M108 77 L137 98 M131 94 L97 104 L93 119 M131 94 L150 100 L152 119', (108,49)),
    "Em pé", "Sentar com controle"),
 "lunge": (
    ('M98 46 L98 88 M98 58 L80 80 M98 58 L116 80 M98 88 L86 119 M98 88 L112 119', (98,31)),
    ('M108 55 L108 91 M108 67 L88 89 M108 67 L125 89 M108 91 L80 104 L76 119 M108 91 L151 103 L151 119', (108,40)),
    "Pés alinhados", "Passo para trás"),
}


def exercise_guide(name):
    """Devolve HTML local e seguro para nomes fixos das rotinas A/B/C."""
    if name not in MOVEMENTS:
        return '<p class="help">Demonstração ainda não disponível para este exercício.</p>'
    kind, setup, action, avoid = MOVEMENTS[name]
    first, last, label_first, label_last = POSES[kind]
    def pose(frame, label, klass):
        path, head = frame
        return (
            f'<g class="{klass}" stroke="#A4135C" stroke-width="7" stroke-linecap="round" '
            f'stroke-linejoin="round" fill="none">'
            f'<circle cx="{head[0]}" cy="{head[1]}" r="11" fill="#FFD9E9" stroke-width="3"/>'
            f'<path d="M{head[0]} {head[1]-11} C{head[0]-6} {head[1]-18} {head[0]-14} {head[1]-16} {head[0]-13} {head[1]-11} '
            f'C{head[0]-12} {head[1]-6} {head[0]-5} {head[1]-7} {head[0]} {head[1]-9} '
            f'C{head[0]+5} {head[1]-7} {head[0]+12} {head[1]-6} {head[0]+13} {head[1]-11} '
            f'C{head[0]+14} {head[1]-16} {head[0]+6} {head[1]-18} {head[0]} {head[1]-11} Z" fill="#FF4F9A"/>'
            f'<path d="{path}"/></g>'
        )
    visual=(
        '<div class="coach-illustration" role="img" aria-label="Imagem de capa estática do exercício: '
        +escape(name,quote=True)+'">'
        '<svg viewBox="0 0 205 138" focusable="false" aria-hidden="true">'
        '<rect x="0" y="0" width="205" height="138" rx="16" fill="#FFD9E9"/>'
        '<circle cx="182" cy="22" r="15" fill="#E9DEF7"/><circle cx="20" cy="24" r="10" fill="#FFF0F6"/>'
        '<path d="M19 123H189" stroke="#E3A8CC" stroke-width="3"/>'
        +('<rect x="16" y="96" width="75" height="12" rx="6" fill="#C9A0C4"/>'
          '<path d="M25 108V123M82 108V123" stroke="#9B7EDE" stroke-width="4"/>'
          if kind == "thrust" else "")
        +pose(last,label_last,"coach-cover")
        +'</svg><div class="coach-caption">Imagem de capa · '+escape(label_last)+'</div>'
        '</div>'
    )
    instructions=(
      '<details class="coach-instructions" open><summary>Como fazer e postura</summary>'
      '<ol><li>'+escape(setup)+'</li><li>'+escape(action)+'</li></ol>'
      '<p class="coach-warning"><strong>Evite:</strong> '+escape(avoid)+'</p>'
      '<p class="help">Se sentir dor, pare. A figura não substitui orientação presencial.</p>'
      '</details>'
    )
    timer=(
      '<div class="coach-timer" data-coach-timer data-seconds="45">'
      '<div class="timer-title">Tempo do exercício (opcional)</div>'
      '<div class="timer-display" data-timer-display role="timer" aria-label="Tempo restante">00:45</div>'
      '<progress data-timer-progress max="100" value="0" aria-label="Progresso do tempo"></progress>'
      '<div class="timer-actions">'
      '<button type="button" class="btn small" data-timer-action="start">Iniciar</button>'
      '<button type="button" class="btn small secondary" data-timer-action="reset">Reiniciar</button>'
      '<button type="button" class="btn small secondary" data-timer-action="work">45 s exercício</button>'
      '<button type="button" class="btn small secondary" data-timer-action="rest">60 s descanso</button>'
      '</div><div class="timer-actions">'
      '<button type="button" class="btn small secondary" data-timer-action="shorter">−15 s</button>'
      '<button type="button" class="btn small secondary" data-timer-action="longer">+15 s</button>'
      '</div><p data-timer-status class="help" aria-live="polite"></p>'
      '<p class="help">Repita no seu ritmo. Tempo não substitui contagem de repetições; registre a série ao terminar.</p>'
      '</div>'
    )
    return visual+instructions+timer
