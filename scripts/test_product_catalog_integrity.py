import hashlib
import json

import pytest

from product_catalog import ProductCatalogError, load_product_catalog


_SHARDS = [f"products.part-{index:03d}.json" for index in range(1, 9)]


def _write_sharded_catalog(folder):
    # ⚠ 2026-12-16 SDI-3 第 2 轮策略：清单与分片必须位于受信引用目录
    #   <root>/references/ 下（与发布形态一致）。
    refs = folder / "references"
    refs.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for index, name in enumerate(_SHARDS, 1):
        products = [{"id": "p-001", "name": "测试产品"}] if index == 1 else []
        shard = {
            "_shard": {
                "format": "openclaw-product-catalog-shard-v1",
                "index": index,
                "count": len(_SHARDS),
                "product_count": len(products),
            },
            "products": products,
        }
        raw = json.dumps(shard, ensure_ascii=False, indent=1).encode("utf-8")
        (refs / name).write_bytes(raw)
        hashes[name] = hashlib.sha256(raw).hexdigest()

    manifest = {
        "_catalog_format": "openclaw-product-catalog-sharded-v1",
        "_meta": {"version": "1.0.0"},
        "product_count": 1,
        "product_shards": _SHARDS,
        "product_shard_sha256": hashes,
        "products": [],
    }
    manifest_path = refs / "products.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest_path


def test_catalog_loads_when_all_shard_hashes_match(tmp_path, monkeypatch):
    monkeypatch.setattr("product_catalog._TRUSTED_INSTALL_ROOT", str(tmp_path))
    manifest = _write_sharded_catalog(tmp_path)
    loaded = load_product_catalog(str(manifest))
    assert loaded["products"] == [{"id": "p-001", "name": "测试产品"}]
    assert "product_shard_sha256" not in loaded


def test_catalog_rejects_valid_json_shard_tampering(tmp_path, monkeypatch):
    monkeypatch.setattr("product_catalog._TRUSTED_INSTALL_ROOT", str(tmp_path))
    manifest = _write_sharded_catalog(tmp_path)
    shard_path = tmp_path / "references" / _SHARDS[0]
    shard = json.loads(shard_path.read_text(encoding="utf-8"))
    shard["products"][0]["name"] = "被篡改产品"
    shard_path.write_text(json.dumps(shard, ensure_ascii=False, indent=1), encoding="utf-8")

    with pytest.raises(ProductCatalogError, match="SHA-256"):
        load_product_catalog(str(manifest))


def test_catalog_rejects_malformed_hash_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr("product_catalog._TRUSTED_INSTALL_ROOT", str(tmp_path))
    manifest = _write_sharded_catalog(tmp_path)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["product_shard_sha256"][_SHARDS[0]] = "not-a-digest"
    manifest.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    with pytest.raises(ProductCatalogError, match="SHA-256"):
        load_product_catalog(str(manifest))

@pytest.mark.skipif(not hasattr(__import__("os"), "O_NOFOLLOW"),
                    reason="当前平台不支持 O_NOFOLLOW")
def test_catalog_rejects_manifest_symlink(tmp_path, monkeypatch):
    root = tmp_path / "skill"
    refs = root / "references"
    refs.mkdir(parents=True)
    external = tmp_path / "external-products.json"
    external.write_text(json.dumps({"products": [{"name": "外部产品"}]}), encoding="utf-8")
    (refs / "products.json").symlink_to(external)
    monkeypatch.setattr("product_catalog._TRUSTED_INSTALL_ROOT", str(root))

    with pytest.raises(ProductCatalogError):
        load_product_catalog(str(refs / "products.json"))


@pytest.mark.skipif(not hasattr(__import__("os"), "O_NOFOLLOW"),
                    reason="当前平台不支持 O_NOFOLLOW")
def test_catalog_rejects_symlinked_references_directory(tmp_path, monkeypatch):
    root = tmp_path / "skill"
    root.mkdir()
    external_refs = tmp_path / "external-references"
    external_refs.mkdir()
    (external_refs / "products.json").write_text(
        json.dumps({"products": [{"name": "外部产品"}]}), encoding="utf-8")
    (root / "references").symlink_to(external_refs, target_is_directory=True)
    monkeypatch.setattr("product_catalog._TRUSTED_INSTALL_ROOT", str(root))

    with pytest.raises(ProductCatalogError):
        load_product_catalog(str(root / "references" / "products.json"))


@pytest.mark.skipif(not hasattr(__import__("os"), "O_NOFOLLOW"),
                    reason="当前平台不支持 O_NOFOLLOW")
def test_catalog_rejects_symlinked_shard(tmp_path, monkeypatch):
    monkeypatch.setattr("product_catalog._TRUSTED_INSTALL_ROOT", str(tmp_path))
    manifest = _write_sharded_catalog(tmp_path)
    shard_path = tmp_path / "references" / _SHARDS[0]
    external_shard = tmp_path / "external-shard.json"
    external_shard.write_bytes(shard_path.read_bytes())
    shard_path.unlink()
    shard_path.symlink_to(external_shard)

    with pytest.raises(ProductCatalogError):
        load_product_catalog(str(manifest))
