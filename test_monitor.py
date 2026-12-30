"""Regressões do monitor. Todos os pagamentos e perfis usados aqui são de teste."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import banco
import main
import painel


class TestMonitor(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.db = banco.abrir(Path(pasta.name) / "teste.sqlite3")
        self.addCleanup(self.db.close)
        self.item = main.Pagamento("a", 7, True, 10, "Teste", "2026-01-01T12:00:00Z")

    def importar(self, *itens, usuario=1):
        with patch.object(main, "consultar_pagina", return_value=(itens, None, 0)):
            return main.consultar_historico(None, usuario, self.db)

    def test_falha_temporaria_permite_nova_tentativa(self):
        with patch.object(main, "consultar_pagina", side_effect=main.FalhaTemporaria("aguarde")):
            with self.assertRaises(main.FalhaTemporaria):
                main.consultar_historico(None, 1, self.db)

    def test_retomada_preserva_pagamento_que_saiu_da_janela(self):
        consulta = banco.iniciar(self.db, 1)
        banco.salvar_pagina(self.db, 1, consulta, 1, [self.item])
        self.importar(self.item, usuario=2)
        resultado = self.importar(replace(self.item, identificador="b", pendente=False))
        self.assertEqual((resultado.recebido, resultado.pendente, resultado.quantidade), (7, 7, 2))
        self.assertTrue(resultado.aviso)
        salvo = banco.ultima_consulta(self.db, 1)
        self.assertEqual(salvo["quantidade"], 2)
        self.assertTrue(salvo["aviso"])

    def test_deduplicacao_liberacao_e_reabertura(self):
        self.importar(self.item, self.item)
        for pendente, totais in [(False, (7, 0)), (True, (0, 7))]:
            item = replace(self.item, pendente=pendente)
            with patch.object(main, "consultar_pagina", return_value=([item, item], None, 0)):
                main.atualizar(None, 1, self.db, revisar=True)
            r = banco.ultima_consulta(self.db, 1)
            self.assertEqual((r["recebido"], r["pendente"]), totais)
            self.assertEqual(r["quantidade"], 1)

    def test_carga_antiga_nao_sobrescreve_consulta_mais_nova(self):
        primeira = banco.iniciar(self.db, 1)
        segunda = banco.iniciar(self.db, 1)
        banco.salvar_pagina(self.db, 1, segunda, 1, [self.item])
        with self.assertRaises(RuntimeError):
            banco.salvar_pagina(self.db, 1, primeira, 1, [replace(self.item, pendente=False)])
        self.assertEqual(banco.listar_grupos(self.db, 1)[0]["pendente"], 7)

    def test_carga_vazia(self):
        resultado = self.importar()
        self.assertEqual(resultado.quantidade, 0)
        self.assertIsNone(resultado.aviso)

    def test_estado_envia_somente_campos_publicos(self):
        perfis = {1: {"nome": "Teste", "interno": "privado"}, 2: {"nome": "Outra"}}
        with patch.object(painel, "perfis", perfis):
            resposta = painel.estado(self.db, {"sessao": object()}, {1})
        self.assertEqual([p["id"] for p in resposta["perfis"]], [1])
        self.assertNotIn("interno", resposta["perfis"][0])
        self.assertNotIn("sessao", resposta["entrada"])

    def test_data_invalida_nao_entra_na_carga_inicial(self):
        with self.assertRaises(RuntimeError):
            self.importar(replace(self.item, criado_em="invalido"))
        self.assertEqual(banco.listar_grupos(self.db, 1), [])

    def test_fechamento_da_sessao_descarta_cookie(self):
        sessao = main.sessao_local("sessao-de-teste")
        sessao.close()
        self.assertFalse(sessao.cookies)

    def test_aba_nao_confirmada_nao_le_pagamentos(self):
        with patch.object(painel, "abas", {}), patch.object(painel, "perfis", {1: {}}):
            with self.assertRaisesRegex(ValueError, "Selecione uma conta"):
                painel.api({"aba": "a" * 36, "acao": "pagamentos", "id": 1})


if __name__ == "__main__":
    unittest.main()
