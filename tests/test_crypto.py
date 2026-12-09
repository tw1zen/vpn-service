# -*- coding: utf-8 -*-
"""Тесты криптографии: JWT, пароли, X25519."""
import base64
import time
import unittest

from app.crypto_lib import crypto
from app.crypto_lib import curve25519


class PasswordTests(unittest.TestCase):
    def test_hash_and_verify(self):
        h = crypto.hash_password("secret123")
        self.assertNotIn("secret123", h)
        self.assertTrue(crypto.verify_password("secret123", h))
        self.assertFalse(crypto.verify_password("wrong", h))

    def test_hash_salted(self):
        h1 = crypto.hash_password("same")
        h2 = crypto.hash_password("same")
        self.assertNotEqual(h1, h2)

    def test_verify_bad_format(self):
        self.assertFalse(crypto.verify_password("x", "garbage"))


class JwtTests(unittest.TestCase):
    def test_roundtrip(self):
        token = crypto.create_access_token(42, "admin")
        claims = crypto.decode_token(token)
        self.assertEqual(claims["sub"], "42")
        self.assertEqual(claims["role"], "admin")

    def test_tampered_signature(self):
        token = crypto.create_access_token(1)
        head, pay, sig = token.split(".")
        tampered = f"{head}.{pay}.{'A' * len(sig)}"
        with self.assertRaises(ValueError):
            crypto.decode_token(tampered)

    def test_refresh_type(self):
        token = crypto.create_refresh_token(7)
        claims = crypto.decode_token(token)
        self.assertEqual(claims["type"], "refresh")
        self.assertEqual(claims["sub"], "7")

    def test_expired(self):
        payload = {"sub": "1", "exp": int(time.time()) - 10}
        token = crypto._encode(payload)
        with self.assertRaises(ValueError):
            crypto.decode_token(token)


class Curve25519Tests(unittest.TestCase):
    def test_rfc7748_vector_1(self):
        """RFC 7748 §5.2, первый тест-вектор."""
        k = bytes.fromhex("a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4")
        u = bytes.fromhex("e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c")
        expected = bytes.fromhex("c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552")
        self.assertEqual(curve25519.x25519(k, u), expected)

    def test_rfc7748_diffie_hellman(self):
        """RFC 7748 §6.1: полный обмен ключами Alice/Bob."""
        alice_priv = bytes.fromhex("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")
        bob_priv = bytes.fromhex("5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb")
        alice_pub_exp = bytes.fromhex("8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a")
        bob_pub_exp = bytes.fromhex("de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f")
        shared_exp = bytes.fromhex("4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742")

        alice_pub = curve25519.public_key(alice_priv)
        bob_pub = curve25519.public_key(bob_priv)
        self.assertEqual(alice_pub, alice_pub_exp)
        self.assertEqual(bob_pub, bob_pub_exp)

        alice_shared = curve25519.x25519(alice_priv, bob_pub)
        bob_shared = curve25519.x25519(bob_priv, alice_pub)
        self.assertEqual(alice_shared, shared_exp)
        self.assertEqual(alice_shared, bob_shared)

    def test_keypair_consistency(self):
        priv = curve25519.generate_private_key()
        self.assertEqual(curve25519.public_key(priv), curve25519.public_key(priv))
        self.assertEqual(len(curve25519.public_key(priv)), 32)

    def test_key_exchange_shared_secret(self):
        a_priv = curve25519.generate_private_key()
        b_priv = curve25519.generate_private_key()
        a_pub = curve25519.public_key(a_priv)
        b_pub = curve25519.public_key(b_priv)
        self.assertEqual(curve25519.x25519(a_priv, b_pub), curve25519.x25519(b_priv, a_pub))

    def test_base64_roundtrip(self):
        priv = curve25519.generate_private_key()
        b64 = curve25519.base64_std(priv)
        self.assertFalse(b64.endswith("="))
        restored = base64.b64decode(b64 + "=" * (-len(b64) % 4))
        self.assertEqual(restored, priv)


if __name__ == "__main__":
    unittest.main()
