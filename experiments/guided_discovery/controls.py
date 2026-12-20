"""Generated branch and budget controls. These are not employer observations."""

import random


def fixtures():
    sites = []
    for i in range(12):
        rng = random.Random(i)
        base = f"https://firm{i}.example/"
        ats = f"https://ats.example/board/{i}/"
        pages = {}

        def add(url, title, links=(), targets=(), state="ok", requests=1):
            pages[url] = dict(
                title=title,
                links=[dict(url=u, anchor=a, context=c) for u, a, c in links],
                targets=list(targets),
                state=state,
                requests=requests,
                bytes=1000,
            )

        hub = ["Early careers", "Start your story", "Our teams", "Emerging talent"][
            i % 4
        ]
        menu = [
            (base + "team", hub, "students and recent graduates"),
            (base + "old", "Graduate awards", "community grants"),
            (base + "err", "Current jobs", "vacancies"),
            (base + "dup", "Graduate engineer", "technical careers"),
        ]
        for j, name in enumerate(
            [
                "News",
                "Projects",
                "Products",
                "Leadership",
                "Investors",
                "Offices",
                "Partners",
                "Research",
                "Events",
                "Our mission",
                "Suppliers",
                "Contact",
            ]
        ):
            menu.append((base + str(j), name, "About us"))
            add(base + str(j), name)
        rng.shuffle(menu)
        add(base, "Welcome", menu)
        add(base + "team", hub, [(ats, "Browse vacancies", "UK programmes")])
        add(
            ats,
            "Board",
            [
                (ats + "1", "Graduate software engineer", "London"),
                (ats + "2", "Graduate analyst", "Manchester"),
                (ats + "3", "Principal engineer", "London"),
            ],
            requests=2,
        )
        add(ats + "1", "Developer", [], ["one"])
        add(ats + "2", "Analyst", targets=["two"])
        add(ats + "3", "Principal")
        add(base + "old", "Awards")
        add(base + "err", "Unavailable", state="failed")
        add(base + "dup", "Developer", targets=["one"])
        sites.append(dict(group=str(i), root=base, pages=pages))
    return sites
