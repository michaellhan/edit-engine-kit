from edit_engine.songswap import new_name, pick_start, short_title


def test_new_name_drops_the_old_song_and_adds_the_new():
    assert new_name("kipchoge-born-to-run-1-59-40", "Born to Run", "MONTAGEM INFERNIA (Slowed)") == \
        "kipchoge-1-59-40-montagem-infernia"
    assert new_name("holloway-points-to-the-floor-final-second-ko", "The Final Countdown", "SYNTHETIC") == \
        "holloway-points-to-the-floor-final-second-ko-synthetic"
    assert new_name("summer-mcintosh-summer-of-69-400-im-gold", "Summer of '69", "Royal Funk") == \
        "summer-mcintosh-400-im-gold-royal-funk"


def test_new_name_keeps_the_topic_and_cleans_the_title():
    assert new_name("pacific-rim-canceling-the-apocalypse-switch-up", "Pacific Rim (Main Theme)",
                    "AINSI BAS LA VIDA (HARDTEKK VERSION)") == \
        "pacific-rim-canceling-the-apocalypse-switch-up-ainsi-bas-la-vida"
    assert new_name("skinner-dodgy-dave", "Bad Reputation", "That's Not Me").endswith("-thats-not-me")
    assert new_name("medina-wave", "Mas Que Nada", "Dernière danse") == "medina-wave-derniere-danse"


def test_short_title_strips_variants():
    assert short_title("NA MIRA (Slowed)") == "na-mira"
    assert short_title("Young Black & Rich (slowed)") == "young-black-rich"


def test_pick_start_lands_a_reachable_drop_on_the_payoff():
    assert pick_start([42.5, 20.0, 80.0], 24.7) == (17.8, 42.5)   # strongest drop after the payoff
    assert pick_start([10.0, 15.0], 24.7) == (0.0, 15.0)          # none reachable: from 0, latest drop
