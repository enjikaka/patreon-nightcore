#!/usr/bin/env python3
"""Run the membership parser and token rebuild against the core module."""
import sys

from wasmtime import Engine, Func, Linker, Module, Store, Trap

BODY = 0x4000
CAMP = 0x9000
TIERS = 0x9100


def link(path):
    engine = Engine()
    store = Store(engine)
    module = Module.from_file(engine, path)
    linker = Linker(engine)

    def stub(ft):
        n = len(list(ft.results))

        def f(*_args):
            if n == 0:
                return None
            if n == 1:
                return 0
            return tuple(0 for _ in range(n))

        return Func(store, ft, f)

    for imp in module.imports:
        linker.define(store, imp.module, imp.name, stub(imp.type))
    inst = linker.instantiate(store, module)
    return store, inst


def write(mem, store, addr, data):
    mem.write(store, data, addr)


def grants(path, body, camp, tiers):
    store, inst = link(path)
    ex = inst.exports(store)
    mem = ex["cm32p2_memory"]
    write(mem, store, BODY, body.encode())
    write(mem, store, CAMP, camp.encode())
    write(mem, store, TIERS, tiers.encode())
    return ex["patron_grants_test"](
        store, BODY, len(body), CAMP, len(camp), TIERS, len(tiers)
    )


def rebuild(path, body):
    store, inst = link(path)
    ex = inst.exports(store)
    mem = ex["cm32p2_memory"]
    raw = body.encode()
    write(mem, store, BODY, raw)
    ok = ex["rebuild_token_test"](store, len(raw))
    if not ok:
        return None
    ptr = ex["token_out_ptr"](store)
    n = ex["token_out_len"](store)
    return bytes(mem.read(store, ptr, ptr + n)).decode()


def member(campaign, tiers, status="active_patron"):
    tier_json = ",".join(tiers)
    return (
        '{"included":[{"type":"member","attributes":{"patron_status":"%s"},'
        '"relationships":{"campaign":{"data":{"id":"%s","type":"campaign"}},'
        '"currently_entitled_tiers":{"data":[%s]}}}]}'
        % (status, campaign, tier_json)
    )


def main():
    path = sys.argv[1]
    camp = "999"
    tier = '{"id":"3014527","type":"tier"}'
    good = member("999", [tier])
    pretty = """
    { "included" : [ { "type" : "member" ,
        "attributes" : { "patron_status" : "former_patron" } ,
        "relationships" : {
          "campaign" : { "data" : { "id" : "999" } } ,
          "currently_entitled_tiers" : { "data" : [ { "id" : "3014527" } ] } } } ] }
    """
    cases = [
        ("matching campaign and tier", good, "3014527", 1),
        ("cancelled but still entitled", member("999", [tier], "former_patron"), "3014527", 1),
        ("pretty-printed tier without type", pretty, "3014527", 1),
        ("active patron empty tiers", member("999", []), "3014527", 0),
        ("active patron other tier", member("999", ['{"id":"1","type":"tier"}']), "3014527", 0),
        ("wrong campaign matching tier", member("1000", [tier]), "3014527", 0),
        ("second configured tier matches", member("999", ['{"id":"42","type":"tier"}']), " 3014527 , 42 ", 1),
        ("type present but not tier", member("999", ['{"id":"3014527","type":"campaign"}']), "3014527", 0),
        ("tier id prefix does not match", member("999", ['{"id":"30145270","type":"tier"}']), "3014527", 0),
        ("empty tier config grants nothing", good, "", 0),
        ("broken json", '{"included":', "3014527", -1),
    ]
    failed = 0
    for name, body, tiers, want in cases:
        got = grants(path, body, camp, tiers)
        print(f"{name}: {got} (want {want})")
        if got != want:
            failed += 1

    token = rebuild(
        path,
        '{"access_token":"abc","refresh_token":"secret-refresh","expires_in":3600,'
        '"scope":"identity","token_type":"Bearer"}',
    )
    print("rebuilt:", token)
    if token is None or "refresh" in token or "abc" not in token or "3600" not in token:
        failed += 1
    store, inst = link(path)
    try:
        inst.exports(store)["cm32p2_realloc"](store, 0, 0, 1, 0xFFFFFFFF)
        print("realloc wrap: no trap")
        failed += 1
    except Trap:
        print("realloc wrap: trapped")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
