"""The releases this project knows, keyed by a short name.

`sha1` lists every image accepted for a release.  Some cartridge dumps carry
the card-protocol key tables in 0x1000-0x3FFF of the image and others have that
area blanked; the program and data are the same in both.
"""

VERSIONS = {
    'us': dict(code='AMCE', title='Mario Kart DS (USA)', sha1=(
        '9dd9da309d0ff9bb56b7e768d5a7a5898d301b66',
        '2a561e45c80452f9cf6eb809ac1419aadf523930')),
    'eu': dict(code='AMCP', title='Mario Kart DS (Europe)', sha1=(
        '55b74fb381ceea65ce8c9a2569c5b645104f2310',
        '4dcfcb26908a42eda34f39eafeef44398d10476d')),
    'jp': dict(code='AMCJ', title='Mario Kart DS (Japan)', sha1=(
        'a732045e7f4c37720ab748febf2b6196d0fa26ea',
        'e70b1fdaae46fcdc623a94624dbeeda09f32cc1d')),
    'kr': dict(code='AMCK', title='Mario Kart DS (Korea)', sha1=(
        'c937c4cb7927e7eab8488894841ee7b353fb5fd9',)),
    'demo_jp': dict(code='A39J', title='Mario Kart DS trial version (Japan)',
                    sha1=('8e5297da624245eb1b8ed9c9405ff16fc68685e1',)),
    'demo_us': dict(code='A39E', title='Mario Kart DS demo version (USA)',
                    sha1=('0f320edd570a930e53fbaa77d1e543287e0e5d17',)),
    'demo_eu': dict(code='AM3P', title='Mario Kart DS versus demo (Europe)',
                    sha1=('381223586bea95763a6698bb13215a02ba2be5e1',)),
}


def identify(sha1):
    for name, info in VERSIONS.items():
        if sha1 in info['sha1']:
            return name
    return None
