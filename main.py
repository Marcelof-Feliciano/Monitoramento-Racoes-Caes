"""main.py — coleta os precos e grava no historico; depois dispara alertas."""
import csv
import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "scrapers"))

import petz
import petlove
import cobasi
import alertas
from base import Resultado, ERRO_EXTRACAO

SCRAPERS = {"petz": petz, "petlove": petlove, "cobasi": cobasi}

RAIZ = os.path.dirname(__file__)
CONFIG = os.path.join(RAIZ, "config.json")
HISTORICO = os.path.join(RAIZ, "storage", "historico.csv")
COLUNAS = ["data_hora", "produto_id", "site", "sku", "url", "preco", "preco_de", "status", "obs"]


def identificar_sku(site, url):
    if site == "petlove":
        m = re.search(r"[?&]sku=([^&]+)", url)
        return m.group(1) if m else ""
    m = re.search(r"-(\d+)(?:$|[/?#])", url)
    return m.group(1) if m else ""


def linha_do_resultado(produto_id, r):
    return {
        "data_hora": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "produto_id": produto_id,
        "site": r.site,
        "sku": identificar_sku(r.site, r.url),
        "url": r.url,
        "preco": "" if r.preco is None else f"{r.preco:.2f}",
        "preco_de": "" if r.preco_de is None else f"{r.preco_de:.2f}",
        "status": r.status,
        "obs": r.obs,
    }


def salvar(linhas):
    os.makedirs(os.path.dirname(HISTORICO), exist_ok=True)
    novo = not os.path.exists(HISTORICO)
    with open(HISTORICO, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLUNAS)
        if novo:
            w.writeheader()
        w.writerows(linhas)


def coletar_tudo(config):
    linhas = []
    coletas_por_produto = {}  # para o modulo de alertas
    for produto in config.get("produtos", []):
        pid = produto["produto_id"]
        coletas_por_produto[pid] = []
        for fonte in produto.get("fontes", []):
            site, url = fonte["site"], fonte["url"]
            modulo = SCRAPERS.get(site)
            if modulo is None:
                r = Resultado(site, url, status=ERRO_EXTRACAO, obs="site sem scraper cadastrado")
            else:
                try:
                    r = modulo.coletar(url)
                except Exception as e:
                    r = Resultado(site, url, status=ERRO_EXTRACAO, obs=f"excecao: {e}"[:150])
            linhas.append(linha_do_resultado(pid, r))
            coletas_por_produto[pid].append(
                {"site": r.site, "preco": r.preco, "url": r.url, "status": r.status}
            )
    return linhas, coletas_por_produto


def main():
    with open(CONFIG, encoding="utf-8") as f:
        config = json.load(f)

    linhas, coletas_por_produto = coletar_tudo(config)
    salvar(linhas)  # grava o historico ANTES de avaliar alertas (menor-historico ja conta hoje)

    print(f"[{datetime.now():%Y-%m-%d %H:%M}] {len(linhas)} coleta(s):")
    for l in linhas:
        preco = f"R$ {l['preco']}".replace(".", ",") if l["preco"] else "(sem valor)"
        print(f"  {l['produto_id']:42} {l['site']:8} {l['status']:14} {preco}")

    # alertas por e-mail (so dispara o que estiver <= limite no config.json)
    alertas.processar(config.get("produtos", []), coletas_por_produto)

    print(f"Gravado em: {HISTORICO}")


if __name__ == "__main__":
    main()
