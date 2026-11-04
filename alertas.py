"""alertas.py — envia e-mail quando um produto fica igual/abaixo do limite.

Regras:
  - Dispara quando o preco, em QUALQUER loja, fica <= 'alerta_abaixo_de' (no config.json).
  - Um e-mail POR PRODUTO.
  - Mostra as lojas em alerta (as duas mais baratas quando houver mais de uma).
    Link: da loja mais barata; se houver EMPATE no menor preco, manda o link das
    duas (ou mais) lojas empatadas, para o cliente escolher.
  - Se o menor preco de hoje for o MENOR ja registrado, acrescenta o destaque.
  - Pode repetir todo dia enquanto seguir baixo.

SILENCIO POR PRODUTO (apos uma compra):
  - Linha opcional no produto do config.json:  "silenciar_ate": "2026-11-25"
  - Enquanto hoje < essa data: continua COLETANDO, mas NAO envia e-mail do produto.
  - Quando hoje >= essa data: volta a enviar sozinho (a linha pode ficar; data
    vencida e ignorada). Produto sem a linha funciona normalmente.

.env (nunca no codigo):
  CONTA_ENVIO=...      SENHA_APP=...      CONTAS_DESTINO=a@x.com, b@y.com
"""
import csv
import os
import re
import smtplib
import ssl
from datetime import date, datetime
from email.message import EmailMessage
from html import escape, unescape

RAIZ = os.path.dirname(__file__)
HISTORICO = os.path.join(RAIZ, "storage", "historico.csv")


def carregar_env():
    env = {}
    caminho = os.path.join(RAIZ, ".env")
    if not os.path.exists(caminho):
        return env
    with open(caminho, encoding="utf-8") as f:
        for linha in f:
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            chave, valor = linha.split("=", 1)
            env[chave.strip()] = valor.strip().strip('"').strip("'")
    return env


def esta_silenciado(produto, hoje=None):
    """True se o produto esta em periodo de silencio (hoje < silenciar_ate).

    Aceita a data em 'AAAA-MM-DD'. Data invalida/ausente => nao silencia (fail-safe:
    na duvida, o e-mail continua funcionando em vez de ficar mudo sem querer).
    Devolve (silenciado: bool, ate: date|None).
    """
    valor = produto.get("silenciar_ate")
    if not valor:
        return False, None
    try:
        ate = datetime.strptime(str(valor).strip(), "%Y-%m-%d").date()
    except ValueError:
        print(f"  [alerta] AVISO: 'silenciar_ate' invalido em {produto.get('produto_id')} "
              f"('{valor}'). Use AAAA-MM-DD. Ignorando o silencio.")
        return False, None
    hoje = hoje or date.today()
    return (hoje < ate), ate


def menor_preco_historico(produto_id):
    if not os.path.exists(HISTORICO):
        return None
    menor = None
    with open(HISTORICO, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row.get("produto_id") != produto_id or row.get("status") != "OK" or not row.get("preco"):
                continue
            try:
                p = float(row["preco"])
            except ValueError:
                continue
            menor = p if menor is None else min(menor, p)
    return menor


def brl(v):
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def avaliar(produto, coletas_do_produto):
    """Decide se dispara e devolve (assunto, corpo_html) ou None."""
    limite = produto.get("alerta_abaixo_de")
    if limite is None:
        return None

    em_alerta = sorted(
        [c for c in coletas_do_produto if c["preco"] is not None and c["preco"] <= limite],
        key=lambda c: c["preco"],
    )
    if not em_alerta:
        return None

    nome = produto["nome"]
    menor_preco = em_alerta[0]["preco"]
    empatadas = [c for c in em_alerta if c["preco"] == menor_preco]

    menor_hist = menor_preco_historico(produto["produto_id"])
    eh_menor_de_todos = menor_hist is not None and menor_preco <= menor_hist

    P = ["Olá!"]

    if len(empatadas) >= 2:
        lojas = " e ".join(e["site"].capitalize() for e in empatadas)
        P.append(f"De acordo com nosso monitoramento, informo que hoje a ração "
                 f"<b>{escape(nome)}</b> está {brl(menor_preco)} na {lojas}. 🐶")
    else:
        loja = em_alerta[0]["site"].capitalize()
        P.append(f"De acordo com nosso monitoramento, informo que hoje a ração "
                 f"<b>{escape(nome)}</b> está {brl(menor_preco)} na {loja}. 🐶")

    if len(em_alerta) >= 2 and em_alerta[1]["preco"] != menor_preco:
        d = em_alerta[1]
        P.append(f"As duas mais baratas de hoje: {em_alerta[0]['site'].capitalize()} "
                 f"{brl(em_alerta[0]['preco'])} e {d['site'].capitalize()} {brl(d['preco'])}.")

    if eh_menor_de_todos:
        P.append("🚨 Este é o <b>MENOR valor já detectado</b> pela equipe desde o início do monitoramento!")

    if len(empatadas) >= 2:
        itens = "".join(
            f'<div>🔗 {e["site"].capitalize()}: <a href="{escape(e["url"])}">{escape(e["url"])}</a></div>'
            for e in empatadas
        )
        P.append("Escolha onde preferir:" + itens)
    else:
        e = em_alerta[0]
        P.append(f'🔗 Link: <a href="{escape(e["url"])}">{escape(e["url"])}</a>')

    P.append("🐾🐕")

    corpo = "".join(f'<p style="margin:0 0 12px">{bloco}</p>' for bloco in P)
    rodape = ('<p style="margin:16px 0 0;font-size:8pt;color:#777">'
              'Este e-mail foi enviado automaticamente pela equipe de IA. '
              'O Programa de Monitoramento pertence à Marcelo Feliciano.</p>')
    html = (f'<div style="font-family:Arial,sans-serif;font-size:10pt;color:#222;'
            f'line-height:1.5">{corpo}{rodape}</div>')

    assunto = "Atenção pro valor da Ração!"
    if eh_menor_de_todos:
        assunto = "🚨 Menor preço já visto — " + assunto
    return assunto, html


def _texto_simples(html):
    t = re.sub(r'<a [^>]*href="([^"]+)"[^>]*>.*?</a>', r"\1", html)
    t = re.sub(r"</p>|</div>", "\n", t)
    t = re.sub(r"<[^>]+>", "", t)
    return unescape(t).strip()


def enviar(assunto, corpo_html, env):
    conta = env.get("CONTA_ENVIO")
    senha = env.get("SENHA_APP")
    destinos = [d.strip() for d in env.get("CONTAS_DESTINO", "").split(",") if d.strip()]
    if not (conta and senha and destinos):
        print("  [alerta] .env incompleto (CONTA_ENVIO / SENHA_APP / CONTAS_DESTINO) — e-mail NAO enviado.")
        return False

    msg = EmailMessage()
    msg["From"] = conta
    msg["To"] = ", ".join(destinos)
    msg["Subject"] = assunto
    msg.set_content(_texto_simples(corpo_html))
    msg.add_alternative(corpo_html, subtype="html")

    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx) as s:
        s.login(conta, senha)
        s.send_message(msg)
    return True


def processar(produtos, coletas_por_produto):
    env = carregar_env()
    for produto in produtos:
        # 1) respeita o silencio por produto (mas a coleta ja aconteceu antes, no main)
        silenciado, ate = esta_silenciado(produto)
        if silenciado:
            print(f"  [alerta] {produto['produto_id']}: silenciado ate {ate:%d/%m/%Y} — e-mail nao enviado.")
            continue

        coletas = coletas_por_produto.get(produto["produto_id"], [])
        resultado = avaliar(produto, coletas)
        if not resultado:
            continue
        assunto, corpo = resultado
        try:
            if enviar(assunto, corpo, env):
                print(f"  [alerta] e-mail enviado: {produto['produto_id']}")
        except Exception as e:
            print(f"  [alerta] FALHA ao enviar ({produto['produto_id']}): {str(e)[:120]}")
