import os
import unittest

# Never connect to production, even if a local .env exists.
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-not-for-production-123456789"
os.environ["FLASK_DEBUG"] = "0"

from app import app, db
from extensoes import limiter
from unittest.mock import patch


class SecurityTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.ctx = app.app_context()
        self.ctx.push()
        db.create_all()
        limiter.enabled = False
        self.client = app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        limiter.enabled = True
        self.ctx.pop()

    def register(self, email):
        response = self.client.post("/api/auth/cadastro", json={
            "nome": "Teste", "email": email, "senha": "SenhaTeste123",
            "lgpd_aceito": True,
        })
        self.assertEqual(response.status_code, 201)
        return response.get_json()["token"]

    def headers(self, token):
        return {"Authorization": "Bearer " + token}

    def test_profile_requires_authentication(self):
        self.assertEqual(self.client.get("/api/auth/perfil").status_code, 401)

    def test_profiles_are_isolated(self):
        a = self.register("a@example.test")
        b = self.register("b@example.test")
        for token, email in [(a, "a@example.test"), (b, "b@example.test")]:
            response = self.client.get("/api/auth/perfil", headers=self.headers(token))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json()["email"], email)

    def test_transactions_are_isolated(self):
        a = self.register("a@example.test")
        b = self.register("b@example.test")
        response = self.client.post("/api/transacoes", headers=self.headers(a),
            json={"descricao": "Compra de teste", "valor": -25})
        self.assertEqual(response.status_code, 201)
        own = self.client.get("/api/transacoes", headers=self.headers(a))
        self.assertEqual(own.status_code, 200)
        rows = own.get_json()
        self.assertEqual(len(rows), 1)
        tid = rows[0]["id"]
        other = self.client.get("/api/transacoes", headers=self.headers(b))
        self.assertEqual(other.status_code, 200)
        self.assertEqual(other.get_json(), [])
        self.assertEqual(self.client.put(f"/api/transacoes/{tid}", headers=self.headers(b),
            json={"descricao": "Alteracao indevida"}).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/transacoes/{tid}", headers=self.headers(b)).status_code, 404)
        own = self.client.get("/api/transacoes", headers=self.headers(a))
        self.assertEqual(own.get_json()[0]["descricao"], "Compra de teste")

    @patch("rotas.autenticacao.enviar_email_senha_alterada")
    def test_password_change_revokes_old_token(self, send_email):
        token = self.register("a@example.test")
        response = self.client.put("/api/auth/senha", headers=self.headers(token),
            json={"senha_atual": "SenhaTeste123", "nova_senha": "NovaSenha456"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/perfil", headers=self.headers(token)).status_code, 401)
        response = self.client.post("/api/auth/login", json={"email": "a@example.test", "senha": "NovaSenha456"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/perfil", headers=self.headers(response.get_json()["token"])).status_code, 200)


if __name__ == "__main__":
    unittest.main()
