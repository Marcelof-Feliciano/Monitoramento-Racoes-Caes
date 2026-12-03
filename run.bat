@echo off
REM ============================================================
REM Executa a coleta, gera o painel e publica no GitHub Pages.
REM Toda a saida vai para logs\run.log
REM %~dp0 = a pasta onde este .bat esta (nao precisa editar caminho)
REM ============================================================
cd /d "%~dp0"
if not exist logs mkdir logs
echo ============================================== >> logs\run.log
echo Execucao: %date% %time% >> logs\run.log

REM 1) Coleta os precos, grava no historico e dispara alertas
python main.py >> logs\run.log 2>&1

REM 2) Gera a pagina atualizada em docs\index.html (--no-open: nao abre navegador)
python analise.py --no-open >> logs\run.log 2>&1

REM 3) Publica no GitHub (somente se houve mudanca) -> GitHub Pages republica sozinho
git add . >> logs\run.log 2>&1
git diff --cached --quiet
if errorlevel 1 (
    git commit -m "Atualizacao automatica do painel - %date%" >> logs\run.log 2>&1
    git push >> logs\run.log 2>&1
    echo Painel publicado no GitHub Pages. >> logs\run.log
) else (
    echo Nada mudou hoje - nada a publicar. >> logs\run.log
)
echo Fim: %date% %time% >> logs\run.log
