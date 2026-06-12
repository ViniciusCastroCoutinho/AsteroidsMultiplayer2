"""Tests for the freeze power-up logic, physics, and networking."""

from core import config as C
from core.collisions import CollisionManager
from core.entities import UFO, Asteroid, Bullet, Ship, Powerup
from core.utils import Vec, Countdown
from core.world import World
from server.protocol import world_to_snapshot
from multiplayer.snapshot import snapshot_to_world


def test_ship_collects_powerup():
    cm = CollisionManager()
    ship = Ship(1, Vec(100, 100))
    ship.invuln.reset(0.0)
    powerup = Powerup(Vec(100, 100), type="freeze")

    result = cm.resolve(
        ships={1: ship},
        bullets=[],
        asteroids=[],
        ufos=[],
        powerups=[powerup]
    )

    assert not powerup.alive
    assert "powerup_acquired" in result.events
    assert "freeze" in result.powerups_to_apply


def test_world_activates_freeze_on_collision():
    world = World(spawn_default_player=True, deathmatch=False)
    # Clear any randomly generated hazards
    world.asteroids.clear()
    world.ufos.clear()
    world.powerups.clear()

    # Place ship and powerup at the same position
    ship = world.get_ship(C.LOCAL_PLAYER_ID)
    ship.pos = Vec(100, 100)
    ship.invuln.reset(0.0)

    powerup = Powerup(Vec(100, 100), type="freeze")
    world.powerups.append(powerup)

    assert not world.freeze_timer.active

    # Run one tick
    world.update(0.1, {})

    # Powerup should be picked up and freeze timer activated
    assert not powerup.alive
    assert len(world.powerups) == 0
    assert world.freeze_timer.active
    # The collision is resolved at the end of the tick, so freeze_timer has just been reset to full duration
    assert abs(world.freeze_timer.remaining - C.FREEZE_DURATION) < 1e-6


def test_frozen_entities_do_not_move():
    world = World(spawn_default_player=False, deathmatch=False)
    world.asteroids.clear()
    world.ufos.clear()

    # Spawn asteroid and UFO
    ast = Asteroid(Vec(100, 100), Vec(50, 50), "L")
    ufo = UFO(Vec(200, 200), small=False, setup_position=False)
    ufo.vel = Vec(100, 0)
    world.asteroids.append(ast)
    world.ufos.append(ufo)

    # Activate freeze timer manually
    world.freeze_timer.reset(C.FREEZE_DURATION)
    assert world.freeze_timer.active

    # Update world simulation
    world.update(0.5, {})

    # Positions should remain unchanged (frozen)
    assert ast.pos.xy == (100.0, 100.0)
    assert ufo.pos.xy == (200.0, 200.0)

    # Let freeze timer expire
    world.update(C.FREEZE_DURATION, {})
    assert not world.freeze_timer.active

    # Update again
    world.update(0.5, {})

    # Positions should now change
    assert ast.pos != Vec(100, 100)
    assert ufo.pos != Vec(200, 200)


def test_freeze_pauses_ufo_spawning_and_wave_generation():
    world = World(spawn_default_player=False, deathmatch=False)
    world.asteroids.clear()
    world.ufos.clear()

    # Force timers near triggering point
    world.ufo_timer.reset(0.1)
    world.wave_cool.reset(0.1)

    world.freeze_timer.reset(C.FREEZE_DURATION)

    # Update world by 0.2s (enough to normally trigger both timers)
    world.update(0.2, {})

    # Since it's frozen, neither timer should trigger, so no new entities spawned
    assert not world.ufos
    assert world.wave == 0


def test_freeze_powerup_serialization_roundtrip():
    world_src = World(spawn_default_player=False, deathmatch=True)
    world_src.powerups.append(Powerup(Vec(150, 250), type="freeze"))
    world_src.freeze_timer.reset(2.5)

    # Serialize
    snap = world_to_snapshot(world_src, names={})

    # Verify snap content
    assert "powerups" in snap
    assert len(snap["powerups"]) == 1
    assert snap["powerups"][0]["x"] == 150
    assert snap["powerups"][0]["y"] == 250
    assert snap["powerups"][0]["type"] == "freeze"
    assert snap["freeze_remaining"] == 2.5

    # Deserialize into destination world
    world_dst = World(spawn_default_player=False, deathmatch=True)
    snapshot_to_world(snap, world_dst)

    # Verify reconstruction
    assert len(world_dst.powerups) == 1
    assert world_dst.powerups[0].pos.xy == (150.0, 250.0)
    assert world_dst.powerups[0].type == "freeze"
    assert world_dst.freeze_timer.remaining == 2.5


def test_asteroid_split_drops_powerup():
    cm = CollisionManager()
    ast = Asteroid(Vec(100, 100), Vec(0, 0), "L")
    b = Bullet(1, Vec(100, 100), Vec(0, 0))

    # Test with 0% drop chance (should not drop)
    old_chance = C.POWERUP_DROP_CHANCE_ASTEROID
    C.POWERUP_DROP_CHANCE_ASTEROID = 0.0
    try:
        result = cm.resolve(ships={}, bullets=[b], asteroids=[ast], ufos=[], powerups=[])
        assert not result.powerups_to_spawn
    finally:
        C.POWERUP_DROP_CHANCE_ASTEROID = old_chance

    # Test with 100% drop chance (should drop)
    ast = Asteroid(Vec(100, 100), Vec(0, 0), "L")
    b = Bullet(1, Vec(100, 100), Vec(0, 0))
    C.POWERUP_DROP_CHANCE_ASTEROID = 1.0
    try:
        result = cm.resolve(ships={}, bullets=[b], asteroids=[ast], ufos=[], powerups=[])
        assert len(result.powerups_to_spawn) == 1
        assert result.powerups_to_spawn[0].xy == (100.0, 100.0)
    finally:
        C.POWERUP_DROP_CHANCE_ASTEROID = old_chance
