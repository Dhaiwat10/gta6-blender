"""Preview renders for build_marine.py (water stand-in / wooden floor live in PRV_Marine)."""
import bpy
from marine_geo import T, R


def has(name):
    return bpy.data.collections.get(name) is not None


def run(stage, render, parts):
    # boats: dock-height three-quarter view ~7 m away + profile
    if has('AST_Skiff'):
        stage(['AST_Skiff'])
        render('skiff_34', (5.0, -4.9, 2.6), (0.0, 0.0, 0.3), 35)
        render('skiff_bow34', (-4.6, 5.2, 2.7), (0.1, 0.0, 0.3), 35)
        render('skiff_profile', (0.0, -11.5, 0.45), (0.0, 0.0, 0.3), 50)
        render('skiff_motor', (-4.3, -2.1, 1.25), (-2.85, 0.0, 0.45), 45)
        render('skiff_console', (-1.9, -1.6, 1.55), (-0.45, 0.0, 0.7), 40)
    if has('AST_CenterConsole'):
        stage(['AST_CenterConsole'])
        render('cc_34', (6.4, -5.3, 3.0), (0.0, 0.0, 0.9), 32)
        render('cc_stern34', (-6.3, -4.6, 2.8), (-0.6, 0.0, 0.9), 32)
        render('cc_profile', (0.0, -15.5, 0.8), (0.0, 0.0, 0.8), 50)
        render('cc_console', (-2.6, -1.9, 2.2), (0.15, 0.0, 1.3), 35)
        render('cc_motors', (-6.0, -2.4, 1.3), (-4.1, 0.0, 0.5), 45)
        render('cc_transom', (-8.5, -0.9, 1.1), (-3.9, 0.0, 0.55), 40)
    if has('AST_Dinghy'):
        stage(['AST_Dinghy'])
        render('dinghy_34', (3.6, -3.5, 2.4), (0.0, 0.0, 0.15), 35)
        render('dinghy_profile', (0.0, -7.0, 0.4), (0.0, 0.0, 0.2), 50)
    if has('AST_Kayak'):
        stage(['AST_Kayak'])
        render('kayak_34', (3.6, -3.4, 2.3), (0.0, 0.0, 0.1), 35)
        render('kayak_profile', (0.0, -7.5, 0.35), (0.0, 0.0, 0.1), 50)
    # props on a wooden floor from ~3 m
    props = [('AST_Cooler', T(0.0, 0.35, 0) @ R('Z', 8)),
             ('AST_Bucket', T(0.95, 0.55, 0)),
             ('AST_Anchor', T(-1.05, -0.35, 0) @ R('Z', -20)),
             ('AST_FishingRod', T(-1.0, -0.85, 0.017) @ R('Z', 180) @ R('Y', -90) @ R('Z', 180)),
             ('AST_MooringBall', T(1.25, -0.25, 0.17)),
             ('AST_Buoy_A', T(0.55, -0.25, 0) @ R('Z', 30)),
             ('AST_Buoy_B', T(0.85, -0.55, 0)),
             ('AST_BuoyCluster', T(-0.75, 1.15, 0))]
    props = [p for p in props if has(p[0])]
    if props:
        stage([], props, env='floor')
        render('props', (0.25, -3.1, 1.9), (0.05, 0.05, 0.25), 30)
        render('props_close', (0.9, -1.7, 1.0), (0.3, 0.0, 0.25), 40)
    if has('AST_TrapStack'):
        stage([], [('AST_TrapStack', T(0, 0, 0))], env='floor')
        render('trapstack', (2.0, 3.5, 1.8), (0.0, 0.0, 0.6), 35)
        stage([], [('AST_LobsterTrap', T(0, 0, 0) @ R('Z', 25))], env='floor')
        render('trap_close', (0.9, -1.2, 1.05), (0.0, 0.0, 0.2), 40)
    if has('AST_ChannelMarker_Green'):
        inst = [('AST_ChannelMarker_Green', T(-2.2, 0, 0)), ('AST_ChannelMarker_Red', T(2.2, 0.0, 0) @ R('Z', -15))]
        stage([], inst)
        render('markers', (3.0, 14.8, 2.2), (0.0, 0.0, 2.2), 50)
        render('marker_top', (-0.6, 3.2, 3.6), (-2.2, 0.0, 3.0), 50)
    if has('AST_Pelican_Perched'):
        import marine_markers as MK
        import marine_mats as MM
        from marine_geo import MB
        stage([], [('AST_Pelican_Perched', T(0.0, 0.0, MK.PILE_TOP + 0.01) @ R('Z', 120))])
        pg, tz = MK.pile_geo(77)
        pile = MB().add(pg, MM.lib('Wood_Pile')).build('PRV_Stage_Pile', bpy.data.collections['PRV_Marine'])
        pile['stage'] = True
        render('pelican_15m', (6.0, 13.5, 3.2), (0.0, 0.0, 3.1), 85)
        render('pelican_close', (1.6, 2.1, 3.9), (0.0, 0.0, 3.75), 50)
    # dusk with navigation / marker lights
    dusk = []
    if has('AST_CenterConsole'):
        dusk.append(('AST_CenterConsole', T(0, 0, 0) @ R('Z', 200)))
    if has('AST_ChannelMarker_Green'):
        dusk += [('AST_ChannelMarker_Green', T(-9.0, 9.0, 0) @ R('Z', 160)),
                 ('AST_ChannelMarker_Red', T(7.0, 12.0, 0) @ R('Z', 200))]
    if dusk:
        stage([], dusk)
        render('dusk_lights', (-1.5, -11.0, 2.4), (0.0, 3.0, 1.5), 35, time_='dusk', samples=64)
