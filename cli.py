"""
Linha de comando (para automatizar / agendar no Windows).

Exemplos:
  python cli.py --entrada "C:\\XML" --saida "C:\\PDF"
  python cli.py --entrada "C:\\XML" --saida "C:\\PDF" --modo separado --nome chave
  python cli.py -e notas.zip -s C:\\PDF --sem-eventos --ordem emitente
"""
from __future__ import annotations

import argparse
import multiprocessing
import os
import sys
from datetime import datetime

from danfe import engine

ORDENS = {"carga": "Ordem de carregamento", "data": "Data de emissão", "numero": "Número",
          "emitente": "Emitente", "tipo": "Tipo de documento", "valor": "Valor"}
NOMES = {"tipo": "Tipo_Número_Emitente", "chave": "Chave de acesso",
         "original": "Nome do XML original", "emitente": "Emitente_Número"}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cli.py", description="Gerador de DANFE em lote")
    ap.add_argument("-e", "--entrada", nargs="+", required=True, help="pastas, XMLs ou ZIPs")
    ap.add_argument("-s", "--saida", required=True, help="pasta de destino dos PDFs")
    ap.add_argument("-m", "--modo", choices=["consolidado", "separado"], default="consolidado")
    ap.add_argument("-o", "--ordem", choices=list(ORDENS), default="data")
    ap.add_argument("-n", "--nome", choices=list(NOMES), default="tipo")
    ap.add_argument("--sem-subpastas", action="store_true", help="nao ler subpastas")
    ap.add_argument("--sem-eventos", action="store_true", help="nao gerar comprovantes de eventos")
    ap.add_argument("--simples", action="store_true", help="nao detalhar tributos por item")
    ap.add_argument("--nfce-a4", action="store_true")
    ap.add_argument("--subpasta-emitente", action="store_true")
    ap.add_argument("--logos", help="pasta com <CNPJ>.png")
    ap.add_argument("--relatorio", action="store_true", help="gera CSV do lote")
    ap.add_argument("--totalizador", choices=["nao", "cabecalho", "final"], default="nao",
                    help="totalizador por aliquota de ICMS")
    ap.add_argument("--cores", action="store_true", help="cores pastel por aliquota de ICMS nos itens")
    ap.add_argument("--excel", metavar="ARQUIVO.xlsx", help="gera tambem o Excel (uma linha por item)")
    ap.add_argument("-j", "--processos", type=int, default=0)
    a = ap.parse_args(argv)

    def prog(i, n, *_):
        sys.stdout.write(f"\r  {i}/{n}")
        sys.stdout.flush()

    print("Lendo XMLs...")
    items, errs = engine.load_paths(a.entrada, not a.sem_subpastas, progress=prog)
    print()
    seen, uniq = set(), []
    for s in items:
        key = (s["kind"], s["chave"])
        if s["chave"] and key in seen:
            continue
        seen.add(key)
        uniq.append(s)
    items = uniq
    engine.mark_cancellations(items)
    if a.sem_eventos:
        items = [s for s in items if s["kind"] not in ("evento", "evento_nfse")]
    key = engine.SORTS.get(ORDENS[a.ordem])
    if key:
        items.sort(key=key)
    for i, s in enumerate(items):
        s["idx"] = i
    if not items:
        print("Nenhum documento valido encontrado.")
        return 1
    if a.modo == "separado":
        engine.plan_outputs(items, a.saida, NOMES[a.nome], a.subpasta_emitente)
    opts = {"detalhar_itens": not a.simples, "nfce_a4": a.nfce_a4, "logos_dir": a.logos,
            "totalizador": a.totalizador, "cores_aliq": a.cores}
    print(f"Gerando {len(items)} documento(s) - modo {a.modo}...")
    res = engine.run_batch(items, opts, a.saida, a.modo, workers=a.processos or None, progress=prog)
    print(f"\nConcluido: {res['ok']} gerado(s) em {res['tempo']:.1f}s")
    for n, e in errs + res["erros"]:
        print(f"  ERRO {n}: {e}")
    if a.excel:
        from danfe.excel import export_excel
        nn, nl, _ = export_excel(items, a.excel)
        print(f"Excel: {a.excel} ({nn} nota(s), {nl} item(ns))")
    if a.relatorio:
        rep = os.path.join(a.saida, f"relatorio_DANFE_{datetime.now():%Y%m%d_%H%M%S}.csv")
        engine.write_report(items, rep, res["results"])
        print(f"Relatorio: {rep}")
    return 0 if not res["erros"] else 2


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
