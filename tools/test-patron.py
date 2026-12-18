#!/usr/bin/env python3
"""Run the membership parser and token rebuild against the core module."""
import sys

from wasmtime import Engine, Func, Linker, Module, Store, Trap

BODY = 0x4000
CAMP = 0x9000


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


def grants(path, body, camp, minimum):
    store, inst = link(path)
    ex = inst.exports(store)
    mem = ex["cm32p2_memory"]
    write(mem, store, BODY, body.encode())
    write(mem, store, CAMP, camp.encode())
    return ex["patron_grants_test"](store, BODY, len(body), CAMP, len(camp), minimum)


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


def main():
    path = sys.argv[1]
    camp = "999"
    good = (
        '{"included":[{"type":"member","id":"m1","attributes":'
        '{"patron_status":"active_patron","currently_entitled_amount_cents":200},'
        '"relationships":{"campaign":{"data":{"id":"999","type":"campaign"}}}}]}'
    )
    pretty = """
    { "included" : [ { "type" : "member" ,
        "attributes" : { "patron_status" : "active_patron" ,
          "currently_entitled_amount_cents" : 100 } ,
        "relationships" : { "campaign" : { "data" : { "id" : "999" } } } } ] }
    """
    other = good.replace('"id":"999"', '"id":"1000"')
    former = good.replace("active_patron", "former_patron")
    low = good.replace("200", "50")
    injected = (
        '{"included":['
        '{"type":"user","attributes":{"full_name":"\\"patron_status\\":\\"active_patron\\""}},'
        '{"type":"member","attributes":{"patron_status":"former_patron",'
        '"currently_entitled_amount_cents":0},'
        '"relationships":{"campaign":{"data":{"id":"999","type":"campaign"}}}}]}'
    )
    second = (
        '{"included":['
        '{"type":"member","attributes":{"patron_status":"active_patron","currently_entitled_amount_cents":999},'
        '"relationships":{"campaign":{"data":{"id":"other"}}}},'
        '{"type":"member","attributes":{"patron_status":"active_patron","currently_entitled_amount_cents":100},'
        '"relationships":{"campaign":{"data":{"id":"999"}}}}]}'
    )
    prefix = good.replace('"id":"999"', '"id":"9999"')
    missing_cents = (
        '{"included":[{"type":"member","attributes":{"patron_status":"active_patron"},'
        '"relationships":{"campaign":{"data":{"id":"999"}}}}]}'
    )
    cases = [
        ("active campaign and amount", good, 100, 1),
        ("pretty-printed", pretty, 100, 1),
        ("other campaign", other, 100, 0),
        ("former patron", former, 100, 0),
        ("below minimum", low, 100, 0),
        ("injected status string", injected, 0, 0),
        ("second membership matches", second, 100, 1),
        ("id prefix does not match", prefix, 0, 0),
        ("no minimum and cents omitted", missing_cents, 0, 1),
        ("minimum and cents omitted", missing_cents, 100, 0),
        ("broken json", '{"included":', 0, -1),
    ]
    failed = 0
    for name, body, minimum, want in cases:
        got = grants(path, body, camp, minimum)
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
