# =============================================================================
#  ZENKAI — EXPORT EN 1 CLIC
#  Auteur : KLEYYN
#
#  Ce que fait l'addon, en un seul bouton :
#     1. Demande quel modèle (FBX) on veut exporter.
#     2. Ouvre un fichier vierge et retire tout ce qu'il contient par défaut.
#     3. Importe le FBX de référence (SK_CHR_Man_Armor_06_Zenkai.FBX).
#     4. Importe le modèle choisi (la « cible »).
#     5. Supprime le mesh de référence (on ne garde que son rig propre).
#     6. Détache la cible de son ancien rig (en gardant sa position) puis
#        supprime cet ancien rig.
#     7. Lie la cible au rig propre « Zenkai_Root » (With Empty Groups).
#     8. Renomme le pivot en « <nom_de_la_cible>_Zenkai » et le mesh pareil
#        (Blender lui ajoute « .001 », c'est normal).
#     9. Ne garde qu'un seul modifier Armature, nommé « Zenkai_Root ».
#    10. Met la frame courante et la frame de début à 0.
#    11. Sélectionne pivot + rig + mesh (le mesh en sélection active).
#    12. Demande le preset d'export FBX (trouvé dans TON Blender).
#    13. Demande où enregistrer (dossier de la cible ouvert par défaut).
#
#  Installation : voir LISEZMOI.md (même dossier).
#  Le bouton se trouve dans : Vue 3D > barre latérale (touche N) > onglet
#  « Zenkai Export », ou bien Fichier > Exporter > Zenkai — Export en 1 clic.
# =============================================================================

bl_info = {
    "name": "Zenkai — Export en 1 clic",
    "author": "KLEYYN",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "Vue 3D > Barre latérale (N) > Zenkai Export  |  Fichier > Exporter",
    "description": "Rigge un modèle sur le squelette Zenkai_Root de référence puis l'exporte en FBX, en un clic.",
    "category": "Import-Export",
}

import ast
import os
import re
import textwrap
import traceback

import bpy
from bpy.props import EnumProperty, StringProperty
from bpy.types import AddonPreferences, Operator, Panel
from bpy_extras.io_utils import ExportHelper, ImportHelper


# -----------------------------------------------------------------------------
#  RÉGLAGES PAR DÉFAUT (modifiables dans les préférences de l'addon)
# -----------------------------------------------------------------------------

ADDON_ID = __package__ or __name__
DEFAULT_REFERENCE_FBX = r"E:\_ZENKAI\_Ressources\SK_CHR_Man_Armor_06_Zenkai.FBX"
DEFAULT_SUFFIX = "_Zenkai"
REF_ARMATURE_NAME = "Zenkai_Root"
COLLECTION_NAME = "Collection"
PRESET_SUBDIR = "operator/export_scene.fbx"
NO_PRESET = "__AUCUN_PRESET__"
LOG_PREFIX = "[Zenkai Export]"
CONSOLE_HINT = ("Le détail technique est dans la console système : "
                "menu Fenêtre > Afficher/Masquer la console système.")

# Les étapes, dans l'ordre, telles qu'affichées dans le panneau.
STEPS = [
    ("check", "Vérifications de départ"),
    ("clean", "Fichier vierge + nettoyage"),
    ("import_ref", "Import du FBX de référence"),
    ("import_target", "Import du modèle cible"),
    ("delete_ref_mesh", "Suppression du mesh de référence"),
    ("unparent", "Détacher la cible, suppr. son rig"),
    ("parent", "Lier à Zenkai_Root (Empty Groups)"),
    ("rename", "Renommer pivot et mesh"),
    ("modifier", "Nettoyer le modifier Armature"),
    ("frames", "Frame courante et Start à 0"),
    ("select", "Sélection pour l'export"),
    ("preset", "Choix du preset d'export"),
    ("export", "Export FBX"),
]
STEP_LABELS = dict(STEPS)


# -----------------------------------------------------------------------------
#  ERREURS ET SUIVI DES ÉTAPES
# -----------------------------------------------------------------------------

class ZenkaiError(Exception):
    """Erreur « expliquée » : quelle étape, ce qui s'est passé, comment corriger."""

    def __init__(self, step, message, hint=""):
        super().__init__(message)
        self.step = step
        self.message = message
        self.hint = hint


# État de la dernière exécution (affiché dans le panneau). Il vit en mémoire
# Python, il survit donc à l'ouverture du fichier vierge.
_state = {}


def _reset_state(target_path, reference_path, suffix):
    _state.clear()
    _state.update(
        target_path=target_path,
        reference_path=reference_path,
        suffix=suffix,
        steps={key: ("PENDING", "") for key, _ in STEPS},
        pivot="",
        armature="",
        meshes=[],
        export_path="",
        error=None,
        warnings=[],
    )


def _log(text):
    print(f"{LOG_PREFIX} {text}")


def _redraw_ui():
    wm = bpy.context.window_manager
    if wm is None:
        return
    for win in wm.windows:
        for area in win.screen.areas:
            area.tag_redraw()


def _set_step(step, status, detail=""):
    if "steps" not in _state:
        return
    _state["steps"][step] = (status, detail)
    _log(f"{STEP_LABELS[step]} : {status}{' — ' + detail if detail else ''}")
    _redraw_ui()


def _warn(text):
    _state.setdefault("warnings", []).append(text)
    _log(f"ATTENTION : {text}")


def _ui_override():
    """Contexte (fenêtre / vue 3D) pour lancer des opérateurs depuis un timer."""
    wm = bpy.context.window_manager
    win = bpy.context.window or (wm.windows[0] if wm and wm.windows else None)
    if win is None:
        return {}
    areas = list(win.screen.areas)
    area = next((a for a in areas if a.type == 'VIEW_3D'), areas[0] if areas else None)
    override = {"window": win, "screen": win.screen}
    if area is not None:
        override["area"] = area
        region = next((r for r in area.regions if r.type == 'WINDOW'), None)
        if region is not None:
            override["region"] = region
    return override


def _wrap(text, width):
    lines = []
    for paragraph in str(text).split("\n"):
        lines.extend(textwrap.wrap(paragraph, width) or [""])
    return lines


def _show_popup(title, lines, icon='INFO'):
    def draw(self, _context):
        for line in lines:
            self.layout.label(text=line)

    wm = bpy.context.window_manager
    if wm is None or not wm.windows:
        return
    try:
        with bpy.context.temp_override(**_ui_override()):
            wm.popup_menu(draw, title=title, icon=icon)
    except Exception:  # la popup est un bonus : l'erreur est aussi dans le panneau
        traceback.print_exc()


def _handle_error(err):
    """Affiche une erreur clairement : panneau + popup + console."""
    if not isinstance(err, ZenkaiError):
        traceback.print_exc()
        err = ZenkaiError(_current_step() or "check",
                          f"Erreur inattendue : {err}",
                          "Ce cas n'était pas prévu par le script. " + CONSOLE_HINT +
                          " Envoie une capture de cette console à KLEYYN.")
    if "steps" in _state:
        _set_step(err.step, "FAILED", err.message)
        _state["error"] = err
    _log(f"ERREUR à l'étape « {STEP_LABELS.get(err.step, err.step)} » : {err.message}")
    if err.hint:
        _log(f"Comment corriger : {err.hint}")

    lines = _wrap(err.message, 90)
    if err.hint:
        lines += ["", "Comment corriger :"] + _wrap(err.hint, 90)
    lines += ["", "Rien n'a été exporté. Corrige le problème puis relance le bouton."]
    _show_popup(f"Zenkai Export — échec : {STEP_LABELS.get(err.step, err.step)}", lines, 'ERROR')


def _current_step():
    for key, _ in STEPS:
        status, _detail = _state.get("steps", {}).get(key, ("PENDING", ""))
        if status == "RUNNING":
            return key
    return None


def _run_step(step, func, *args):
    """Lance une étape : la marque en cours, puis faite (ou en erreur)."""
    _set_step(step, "RUNNING")
    try:
        result = func(*args)
    except ZenkaiError:
        raise
    except Exception as exc:
        traceback.print_exc()
        raise ZenkaiError(step, f"Erreur inattendue pendant cette étape : {exc}",
                          CONSOLE_HINT + " Si le problème persiste, envoie une capture à KLEYYN.") from exc
    detail = result[0] if isinstance(result, tuple) else result
    _set_step(step, "DONE", detail if isinstance(detail, str) else "")
    return result


# -----------------------------------------------------------------------------
#  PRÉFÉRENCES
# -----------------------------------------------------------------------------

class ZENKAI_AP_preferences(AddonPreferences):
    bl_idname = ADDON_ID

    reference_fbx: StringProperty(
        name="FBX de référence",
        description="FBX qui contient le rig propre « Zenkai_Root » (Man_Armor_06)",
        subtype='FILE_PATH',
        default=DEFAULT_REFERENCE_FBX,
    )
    suffix: StringProperty(
        name="Suffixe du pivot",
        description="Ajouté au nom de la cible pour nommer le pivot (ex : w_kiri_hoshigaki_kid_Zenkai)",
        default=DEFAULT_SUFFIX,
    )
    last_target_dir: StringProperty(
        name="Dernier dossier de modèle",
        description="Dossier ouvert par défaut quand on choisit le modèle à exporter",
        subtype='DIR_PATH',
        default="",
    )
    last_preset: StringProperty(
        name="Dernier preset utilisé",
        description="Preset présélectionné la prochaine fois",
        default="",
    )

    def draw(self, _context):
        layout = self.layout
        layout.label(text="Fichier FBX qui contient le rig propre Zenkai_Root :")
        layout.prop(self, "reference_fbx", text="")
        if not os.path.isfile(bpy.path.abspath(self.reference_fbx)):
            layout.label(text="Fichier introuvable : choisis le bon chemin ci-dessus.", icon='ERROR')
        layout.prop(self, "suffix")
        layout.prop(self, "last_target_dir")


class _DefaultPrefs:
    """Utilisé seulement si le script est lancé sans être installé comme addon."""
    reference_fbx = DEFAULT_REFERENCE_FBX
    suffix = DEFAULT_SUFFIX
    last_target_dir = ""
    last_preset = ""


_fallback_prefs = _DefaultPrefs()


def _prefs():
    addon = bpy.context.preferences.addons.get(ADDON_ID)
    return addon.preferences if addon else _fallback_prefs


# -----------------------------------------------------------------------------
#  VÉRIFICATIONS
# -----------------------------------------------------------------------------

def _fbx_operators_available():
    try:
        bpy.ops.import_scene.fbx.get_rna_type()
        bpy.ops.export_scene.fbx.get_rna_type()
        return True
    except Exception:
        return False


def _check_fbx_addon():
    if not _fbx_operators_available():
        raise ZenkaiError(
            "check",
            "L'import/export FBX de Blender n'est pas activé.",
            "Va dans Édition > Préférences > Add-ons (ou Extensions), cherche « FBX » et coche "
            "« Import-Export: FBX format », puis relance.")


def _check_reference(path):
    if not path.strip():
        raise ZenkaiError(
            "check", "Aucun FBX de référence n'est renseigné.",
            "Dans le panneau Zenkai Export (touche N), renseigne le chemin du fichier "
            "SK_CHR_Man_Armor_06_Zenkai.FBX.")
    if not os.path.isfile(path):
        raise ZenkaiError(
            "check", f"FBX de référence introuvable : {path}",
            "Le fichier a été déplacé/renommé, ou ce PC n'a pas le même disque. Dans le panneau "
            "Zenkai Export (touche N), clique sur l'icône dossier du champ « FBX de référence » "
            "et choisis SK_CHR_Man_Armor_06_Zenkai.FBX.")
    if not path.lower().endswith(".fbx"):
        raise ZenkaiError("check", f"Le fichier de référence n'est pas un .fbx : {path}",
                          "Choisis le fichier SK_CHR_Man_Armor_06_Zenkai.FBX.")


def _check_target(path, reference_path):
    if not path or os.path.isdir(path):
        raise ZenkaiError("check", "Aucun fichier n'a été sélectionné.",
                          "Clique sur un fichier .fbx dans l'explorateur avant de valider.")
    if not os.path.isfile(path):
        raise ZenkaiError("check", f"Fichier introuvable : {path}",
                          "Vérifie que le fichier existe toujours et que le nom est bien orthographié.")
    if not path.lower().endswith(".fbx"):
        raise ZenkaiError("check", f"Ce fichier n'est pas un FBX : {os.path.basename(path)}",
                          "Le script n'accepte que les fichiers .fbx. Exporte d'abord ton modèle en FBX.")
    if os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(reference_path)):
        raise ZenkaiError("check", "Tu as choisi le FBX de référence comme modèle à exporter.",
                          "Choisis le FBX du modèle à rigger (ex : w_kiri_hoshigaki_kid.fbx), "
                          "pas SK_CHR_Man_Armor_06_Zenkai.FBX.")


# -----------------------------------------------------------------------------
#  LES ÉTAPES DU PIPELINE
# -----------------------------------------------------------------------------

def prepare_empty_scene():
    """Après l'ouverture du fichier vierge : enlève tout ce qui reste par défaut."""
    scene = bpy.context.scene
    for other in [s for s in bpy.data.scenes if s != scene]:
        bpy.data.scenes.remove(other)
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)
    bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)

    col = bpy.data.collections.new(COLLECTION_NAME)
    scene.collection.children.link(col)
    view_layer = bpy.context.view_layer
    view_layer.active_layer_collection = view_layer.layer_collection.children[col.name]
    return "scène vide, collection « Collection » prête"


def _import_fbx(step, path, what):
    before = {o.as_pointer() for o in bpy.data.objects}
    try:
        result = bpy.ops.import_scene.fbx(filepath=path)
    except Exception as exc:
        traceback.print_exc()
        raise ZenkaiError(
            step, f"Blender n'a pas réussi à importer {what} : {os.path.basename(path)}\n{exc}",
            "Le FBX est peut-être corrompu, trop ancien (format ASCII / version < 7100) ou en cours "
            "d'écriture par un autre logiciel. Essaie de l'ouvrir à la main (Fichier > Importer > FBX) "
            "pour voir l'erreur, puis ré-exporte-le depuis le logiciel d'origine.") from exc
    if 'FINISHED' not in result:
        raise ZenkaiError(step, f"L'import de {what} a été annulé ({os.path.basename(path)}).",
                          "Réessaie ; si ça recommence, importe le fichier à la main pour voir le message de Blender.")
    new_objects = [o for o in bpy.data.objects if o.as_pointer() not in before]
    if not new_objects:
        raise ZenkaiError(step, f"{what.capitalize()} ne contient aucun objet : {os.path.basename(path)}",
                          "Le FBX est vide. Vérifie que c'est le bon fichier.")
    return new_objects


def import_reference(path):
    objects = _import_fbx("import_ref", path, "le FBX de référence")
    armatures = [o for o in objects if o.type == 'ARMATURE']
    if not armatures:
        raise ZenkaiError(
            "import_ref", "Le FBX de référence ne contient aucun squelette (armature).",
            "Le chemin « FBX de référence » ne pointe pas sur le bon fichier. Il doit pointer sur "
            "SK_CHR_Man_Armor_06_Zenkai.FBX (qui contient le rig Zenkai_Root).")
    armature = next((a for a in armatures if a.name == REF_ARMATURE_NAME), None)
    if armature is None:
        if len(armatures) > 1:
            raise ZenkaiError(
                "import_ref",
                f"Le FBX de référence contient plusieurs squelettes et aucun ne s'appelle « {REF_ARMATURE_NAME} » : "
                + ", ".join(a.name for a in armatures),
                "Vérifie que le FBX de référence est bien SK_CHR_Man_Armor_06_Zenkai.FBX.")
        armature = armatures[0]
        _warn(f"Le squelette de référence s'appelle « {armature.name} » (attendu : {REF_ARMATURE_NAME}).")

    pivot = armature.parent
    if pivot is None or pivot.type != 'EMPTY':
        raise ZenkaiError(
            "import_ref",
            f"Le squelette « {armature.name} » n'est pas sous un pivot (Empty) dans le FBX de référence.",
            "Le script s'attend à la hiérarchie : pivot SK_CHR_Man_Armor_06_Zenkai > Zenkai_Root > mesh. "
            "Vérifie que tu utilises le bon FBX de référence.")
    ref_meshes = [o for o in objects if o.type == 'MESH']
    detail = f"pivot « {pivot.name} », rig « {armature.name} »"
    return detail, pivot, armature, ref_meshes


def import_target(path):
    objects = _import_fbx("import_target", path, "le modèle cible")
    meshes = [o for o in objects if o.type == 'MESH']
    others = [o for o in objects if o.type != 'MESH']
    if not meshes:
        kinds = ", ".join(sorted({o.type for o in objects}))
        raise ZenkaiError(
            "import_target", f"Le modèle choisi ne contient aucun mesh (seulement : {kinds}).",
            "Choisis le FBX qui contient le vêtement / l'armure à exporter.")
    names = ", ".join(m.name for m in meshes)
    if len(meshes) > 1:
        _warn(f"Le modèle contient {len(meshes)} meshes ({names}) : ils seront tous liés au rig. "
              f"Le nom du pivot sera tiré du nom du fichier.")
    return f"{len(meshes)} mesh(es) : {names}", meshes, others


def delete_reference_meshes(ref_meshes):
    if not ref_meshes:
        _warn("Le FBX de référence ne contenait pas de mesh à supprimer.")
        return "aucun mesh de référence"
    names = []
    for obj in ref_meshes:
        names.append(obj.name)
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data is not None and data.users == 0:
            bpy.data.meshes.remove(data)
    return "supprimé : " + ", ".join(names)


def unparent_target(meshes, others):
    """Clear Parent and Keep Transformation, puis supprime l'ancien rig de la cible."""
    bpy.context.view_layer.update()
    for mesh in meshes:
        world = mesh.matrix_world.copy()
        mesh.parent = None
        mesh.matrix_world = world
    had_rig = any(o.type == 'ARMATURE' for o in others)
    removed = []
    for obj in others:
        removed.append(f"{obj.name} ({obj.type.lower()})")
        bpy.data.objects.remove(obj, do_unlink=True)
    if not had_rig:
        _warn("Le modèle cible n'avait pas de rig : il est quand même lié à Zenkai_Root (groupes vides).")
    return "supprimé : " + (", ".join(removed) if removed else "rien")


def parent_to_reference_rig(meshes, armature):
    """Ctrl+P > With Empty Groups, comme à la main."""
    view_layer = bpy.context.view_layer
    for obj in view_layer.objects:
        obj.hide_set(False)
        obj.select_set(False)
    for mesh in meshes:
        mesh.hide_select = False
        mesh.select_set(True)
    armature.hide_select = False
    armature.select_set(True)
    view_layer.objects.active = armature

    try:
        result = bpy.ops.object.parent_set(type='ARMATURE_NAME')
    except Exception as exc:
        traceback.print_exc()
        raise ZenkaiError("parent", f"Blender a refusé de lier le modèle au rig : {exc}",
                          "Vérifie que tu es en Object Mode dans la vue 3D, puis relance.") from exc
    if 'FINISHED' not in result:
        raise ZenkaiError("parent", "La liaison au rig (With Empty Groups) a été annulée par Blender.",
                          "Relance le bouton ; si ça recommence, " + CONSOLE_HINT)
    for mesh in meshes:
        if mesh.parent != armature:
            raise ZenkaiError("parent", f"Le mesh « {mesh.name} » n'a pas été lié au rig « {armature.name} ».",
                              CONSOLE_HINT)
    return f"{len(meshes)} mesh(es) liés à « {armature.name} »"


def _base_name(meshes, target_path):
    if len(meshes) == 1:
        name = meshes[0].name
    else:
        name = os.path.splitext(os.path.basename(target_path))[0]
    return re.sub(r"\.\d{3,}$", "", name)  # enlève un éventuel « .001 »


def rename_pivot_and_meshes(pivot, meshes, target_path, suffix):
    base = _base_name(meshes, target_path)
    if not base:
        raise ZenkaiError("rename", "Impossible de déduire le nom du modèle (nom vide).",
                          "Renomme le mesh ou le fichier FBX du modèle puis relance.")
    new_name = base if base.endswith(suffix) else base + suffix

    # On libère le nom d'abord (au cas où un mesh s'appellerait déjà ainsi).
    for mesh in meshes:
        mesh.name = "__zenkai_tmp__"
    pivot.name = new_name
    if pivot.name != new_name:
        raise ZenkaiError(
            "rename", f"Blender n'a pas pu nommer le pivot « {new_name} » (il est devenu « {pivot.name} »).",
            "Le nom est probablement trop long pour Blender. Raccourcis le nom du mesh / du fichier "
            "du modèle puis relance.")
    for mesh in meshes:
        mesh.name = new_name  # Blender ajoute « .001 » : c'est voulu.
    mesh_names = ", ".join(m.name for m in meshes)
    return f"pivot « {pivot.name} », mesh « {mesh_names} »", pivot.name, [m.name for m in meshes]


def clean_armature_modifiers(meshes, armature):
    """Supprime l'ancien modifier (vide) et renomme le bon en « Zenkai_Root »."""
    removed = []
    for mesh in meshes:
        kept = None
        for mod in list(mesh.modifiers):
            if mod.type != 'ARMATURE':
                continue
            if mod.object == armature and kept is None:
                kept = mod
            else:
                removed.append(mod.name)
                mesh.modifiers.remove(mod)
        if kept is None:
            raise ZenkaiError(
                "modifier", f"Aucun modifier Armature ne pointe vers « {armature.name} » sur « {mesh.name} ».",
                "La liaison au rig n'a pas créé de modifier. " + CONSOLE_HINT)
        kept.name = armature.name
    return f"1 modifier « {armature.name} » gardé, supprimé : {', '.join(removed) or 'rien'}"


def set_frames_to_zero():
    scene = bpy.context.scene
    scene.frame_start = 0
    scene.frame_set(0)
    return "frame courante = 0, Start = 0"


def select_for_export(pivot, armature, meshes):
    view_layer = bpy.context.view_layer
    for obj in view_layer.objects:
        obj.select_set(False)
    for obj in [pivot, armature] + list(meshes):
        obj.hide_set(False)
        obj.select_set(True)
    view_layer.objects.active = meshes[0]
    return f"actif : « {meshes[0].name} »"


def build_rig(target_path, reference_path, suffix):
    """Étapes 3 à 11. Les objets sont suivis par référence, jamais par nom."""
    _detail, pivot, armature, ref_meshes = _run_step("import_ref", import_reference, reference_path)
    _detail, meshes, others = _run_step("import_target", import_target, target_path)
    _run_step("delete_ref_mesh", delete_reference_meshes, ref_meshes)
    _run_step("unparent", unparent_target, meshes, others)
    _run_step("parent", parent_to_reference_rig, meshes, armature)
    _detail, pivot_name, mesh_names = _run_step("rename", rename_pivot_and_meshes,
                                                pivot, meshes, target_path, suffix)
    _run_step("modifier", clean_armature_modifiers, meshes, armature)
    _run_step("frames", set_frames_to_zero)
    _run_step("select", select_for_export, pivot, armature, meshes)
    _state.update(pivot=pivot_name, armature=armature.name, meshes=mesh_names)


def _resolve_rig():
    """Retrouve pivot / rig / meshes préparés (pour l'export ou un ré-export)."""
    pivot = bpy.data.objects.get(_state.get("pivot", ""))
    armature = bpy.data.objects.get(_state.get("armature", ""))
    meshes = [bpy.data.objects.get(n) for n in _state.get("meshes", [])]
    if pivot is None or armature is None or not meshes or any(m is None for m in meshes):
        return None
    return pivot, armature, meshes


# -----------------------------------------------------------------------------
#  PRESETS D'EXPORT FBX
# -----------------------------------------------------------------------------

_preset_items_cache = []  # Blender exige de garder une référence aux items


def find_fbx_presets():
    """Tous les presets FBX de CE Blender : [(chemin, nom affiché)]."""
    found = {}
    for folder in bpy.utils.preset_paths(PRESET_SUBDIR):
        try:
            files = sorted(os.listdir(folder))
        except OSError:
            continue
        for filename in files:
            if filename.lower().endswith(".py"):
                stem = os.path.splitext(filename)[0]
                found.setdefault(stem, os.path.join(folder, filename))  # le dossier utilisateur passe en premier
    return [(path, bpy.path.display_name(stem)) for stem, path in sorted(found.items())]


def _preset_enum_items(_self, _context):
    items = [(path, name, f"Preset : {path}") for path, name in find_fbx_presets()]
    items.append((NO_PRESET, "Aucun preset (réglages FBX par défaut de Blender)",
                  "Exporte avec les réglages par défaut de Blender, sans preset"))
    _preset_items_cache[:] = items
    return _preset_items_cache


def read_fbx_preset(path):
    """Lit un preset FBX sans l'exécuter : renvoie (réglages valides, réglages ignorés)."""
    try:
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), filename=path)
    except (OSError, SyntaxError, UnicodeDecodeError) as exc:
        raise ZenkaiError("preset", f"Impossible de lire le preset : {os.path.basename(path)}\n{exc}",
                          "Le fichier preset est peut-être abîmé. Recrée-le : Fichier > Exporter > FBX, "
                          "règle les options puis clique sur « + » à côté de « Operator Presets ».") from exc

    valid_props = set(bpy.ops.export_scene.fbx.get_rna_type().properties.keys())
    settings, ignored = {}, []
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1):
            continue
        target = node.targets[0]
        if not (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                and target.value.id == "op"):
            continue
        key = target.attr
        if key in {"filepath", "check_existing", "filter_glob"}:
            continue  # la destination est choisie dans l'explorateur
        try:
            value = ast.literal_eval(node.value)
        except ValueError:
            ignored.append(key)
            continue
        if key in valid_props:
            settings[key] = value
        else:
            ignored.append(key)
    return settings, ignored


# -----------------------------------------------------------------------------
#  TIMERS : enchaînement après l'ouverture du fichier vierge
# -----------------------------------------------------------------------------

def _timer_open_blank_file():
    try:
        _set_step("clean", "RUNNING")
        with bpy.context.temp_override(**_ui_override()):
            bpy.ops.wm.read_homefile(use_empty=True, load_ui=False)
    except Exception as exc:
        traceback.print_exc()
        _handle_error(ZenkaiError(
            "clean", f"Impossible d'ouvrir un fichier vierge : {exc}",
            "Fais Fichier > Nouveau > Général à la main, puis relance le bouton. " + CONSOLE_HINT))
        return None
    bpy.app.timers.register(_timer_build_rig, first_interval=0.1, persistent=True)
    return None


def _timer_build_rig():
    try:
        with bpy.context.temp_override(**_ui_override()):
            _run_step("clean", prepare_empty_scene)
            build_rig(_state["target_path"], _state["reference_path"], _state["suffix"])
            bpy.ops.zenkai.choose_preset('INVOKE_DEFAULT')
    except Exception as exc:
        _handle_error(exc)
    return None


# -----------------------------------------------------------------------------
#  OPÉRATEURS (les boutons)
# -----------------------------------------------------------------------------

class ZENKAI_OT_one_click_export(Operator):
    """Rigge un modèle sur Zenkai_Root et l'exporte en FBX : choisis le modèle, le preset et la destination"""
    bl_idname = "zenkai.one_click_export"
    bl_label = "Export Zenkai en 1 clic"

    def invoke(self, context, _event):
        try:
            _check_fbx_addon()
            _check_reference(bpy.path.abspath(_prefs().reference_fbx))
        except ZenkaiError as err:
            _state.clear()
            _handle_error(err)
            return {'CANCELLED'}
        if bpy.data.is_dirty:
            return context.window_manager.invoke_props_dialog(self, width=480)
        return self.execute(context)

    def draw(self, _context):
        col = self.layout.column(align=True)
        col.label(text="Le fichier actuel a des modifications NON sauvegardées.", icon='ERROR')
        col.label(text="Le script va ouvrir un fichier vierge : ces modifications seront perdues.")
        col.separator()
        col.label(text="Clique en dehors pour annuler et sauvegarder d'abord (Ctrl+S),")
        col.label(text="ou clique sur OK pour continuer quand même.")

    def execute(self, _context):
        bpy.ops.zenkai.pick_target('INVOKE_DEFAULT')
        return {'FINISHED'}


class ZENKAI_OT_pick_target(Operator, ImportHelper):
    """Choisis le FBX du modèle à rigger et exporter"""
    bl_idname = "zenkai.pick_target"
    bl_label = "Exporter ce modèle"
    bl_options = {'INTERNAL'}

    filename_ext = ".fbx"
    filter_glob: StringProperty(default="*.fbx", options={'HIDDEN'})

    def invoke(self, context, _event):
        prefs = _prefs()
        start_dir = bpy.path.abspath(prefs.last_target_dir)
        if not os.path.isdir(start_dir):
            start_dir = os.path.dirname(bpy.path.abspath(prefs.reference_fbx))
        if os.path.isdir(start_dir):
            self.filepath = os.path.join(start_dir, "")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def draw(self, _context):
        col = self.layout.column(align=True)
        col.label(text="Choisis le FBX du modèle", icon='INFO')
        col.label(text="à rigger et exporter.")
        col.label(text="Un fichier vierge va s'ouvrir.")

    def execute(self, _context):
        prefs = _prefs()
        target = bpy.path.abspath(self.filepath)
        reference = bpy.path.abspath(prefs.reference_fbx)
        _reset_state(target, reference, prefs.suffix or DEFAULT_SUFFIX)
        _set_step("check", "RUNNING")
        try:
            _check_fbx_addon()
            _check_reference(reference)
            _check_target(target, reference)
        except ZenkaiError as err:
            _handle_error(err)
            return {'CANCELLED'}
        prefs.last_target_dir = os.path.dirname(target)
        _set_step("check", "DONE", os.path.basename(target))
        # La suite se fait après la fermeture de l'explorateur (ouverture du fichier vierge).
        bpy.app.timers.register(_timer_open_blank_file, first_interval=0.05, persistent=True)
        return {'FINISHED'}


class ZENKAI_OT_choose_preset(Operator):
    """Choisis le preset d'export FBX puis la destination du fichier"""
    bl_idname = "zenkai.choose_preset"
    bl_label = "Exporter le modèle Zenkai"

    preset: EnumProperty(name="Preset FBX", description="Presets d'export FBX trouvés dans ton Blender",
                         items=_preset_enum_items)

    @classmethod
    def poll(cls, _context):
        return _resolve_rig() is not None

    def invoke(self, context, _event):
        identifiers = [item[0] for item in _preset_enum_items(self, context)]
        last = _prefs().last_preset
        if last in identifiers:
            self.preset = last
        elif len(identifiers) > 1:
            self.preset = identifiers[0]
        else:
            self.preset = NO_PRESET
        _set_step("preset", "RUNNING")
        return context.window_manager.invoke_props_dialog(self, width=520)

    def draw(self, context):
        layout = self.layout
        box = layout.box()
        box.label(text="Modèle prêt à l'export :", icon='CHECKMARK')
        rig = _resolve_rig()
        if rig:
            pivot, armature, meshes = rig
            box.label(text=f"Pivot :  {pivot.name}", icon='EMPTY_AXIS')
            box.label(text=f"Rig :  {armature.name}", icon='ARMATURE_DATA')
            for mesh in meshes:
                box.label(text=f"Mesh :  {mesh.name}", icon='MESH_DATA')
        for warning in _state.get("warnings", []):
            for i, line in enumerate(_wrap(warning, 80)):
                layout.label(text=line, icon='ERROR' if i == 0 else 'BLANK1')

        layout.separator()
        layout.label(text="1. Choisis le preset d'export FBX :")
        layout.prop(self, "preset", text="")
        if len(_preset_items_cache) <= 1:
            layout.label(text="Aucun preset FBX trouvé dans ton Blender.", icon='ERROR')
            layout.label(text="Pour en créer un : Fichier > Exporter > FBX, règle les options,", icon='BLANK1')
            layout.label(text="puis « + » à côté de « Operator Presets ».", icon='BLANK1')
        layout.label(text="2. Clique sur OK, puis choisis où enregistrer le FBX.")

    def execute(self, _context):
        if self.preset != NO_PRESET and not os.path.isfile(self.preset):
            _handle_error(ZenkaiError("preset", f"Le preset n'existe plus : {self.preset}",
                                      "Il a été supprimé ou déplacé. Relance l'export et choisis-en un autre."))
            return {'CANCELLED'}
        _prefs().last_preset = self.preset
        name = "aucun (défaut Blender)" if self.preset == NO_PRESET else \
            bpy.path.display_name(os.path.splitext(os.path.basename(self.preset))[0])
        _set_step("preset", "DONE", name)
        bpy.ops.zenkai.export_fbx('INVOKE_DEFAULT', preset_path=self.preset)
        return {'FINISHED'}


class ZENKAI_OT_export_fbx(Operator, ExportHelper):
    """Exporte le modèle Zenkai en FBX avec le preset choisi"""
    bl_idname = "zenkai.export_fbx"
    bl_label = "Exporter le FBX"
    bl_options = {'INTERNAL'}

    filename_ext = ".fbx"
    filter_glob: StringProperty(default="*.fbx", options={'HIDDEN'})
    preset_path: StringProperty(options={'HIDDEN'})

    @classmethod
    def poll(cls, _context):
        return _resolve_rig() is not None

    def invoke(self, context, _event):
        target_dir = os.path.dirname(_state.get("target_path", ""))
        if not os.path.isdir(target_dir):
            target_dir = os.path.dirname(bpy.data.filepath) or os.path.expanduser("~")
        self.filepath = os.path.join(target_dir, _state.get("pivot", "Zenkai") + self.filename_ext)
        _set_step("export", "RUNNING", "choix de la destination…")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def draw(self, _context):
        col = self.layout.column(align=True)
        col.label(text="Choisis où enregistrer le FBX.", icon='INFO')
        col.label(text="Le dossier du modèle importé")
        col.label(text="est ouvert par défaut.")

    def execute(self, context):
        try:
            path = self._export(context)
        except Exception as exc:
            _handle_error(exc)
            return {'CANCELLED'}
        self.report({'INFO'}, f"Export Zenkai terminé : {path}")
        lines = [f"Fichier : {path}"]
        lines += [f"Attention : {w}" for w in _state.get("warnings", [])]
        _show_popup("Zenkai Export — terminé !", lines, 'CHECKMARK')
        return {'FINISHED'}

    def _export(self, context):
        path = bpy.path.abspath(self.filepath)
        if not path.lower().endswith(".fbx"):
            path += ".fbx"
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            raise ZenkaiError("export", f"Le dossier de destination n'existe pas : {folder}",
                              "Choisis un dossier existant dans l'explorateur.")
        if not os.access(folder, os.W_OK):
            raise ZenkaiError("export", f"Pas le droit d'écrire dans : {folder}",
                              "Choisis un autre dossier, ou vérifie que le disque n'est pas protégé en écriture.")
        if os.path.isfile(path) and not os.access(path, os.W_OK):
            raise ZenkaiError("export", f"Le fichier existant est verrouillé : {path}",
                              "Il est sûrement ouvert dans un autre logiciel (Unreal, un autre Blender…). "
                              "Ferme-le ou choisis un autre nom.")

        rig = _resolve_rig()
        if rig is None:
            raise ZenkaiError("export", "Le modèle préparé n'existe plus dans la scène (supprimé ou renommé).",
                              "Relance le bouton « Export Zenkai en 1 clic » depuis le début.")
        pivot, armature, meshes = rig
        if context.object and context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        select_for_export(pivot, armature, meshes)  # au cas où la sélection a changé

        settings, ignored = ({}, [])
        if self.preset_path and self.preset_path != NO_PRESET:
            settings, ignored = read_fbx_preset(self.preset_path)
        if ignored:
            _warn("Options du preset ignorées (inconnues de cette version de Blender) : " + ", ".join(ignored))

        _set_step("export", "RUNNING", os.path.basename(path))
        try:
            result = bpy.ops.export_scene.fbx(filepath=path, **settings)
        except (TypeError, ValueError) as exc:
            traceback.print_exc()
            raise ZenkaiError("export", f"Le preset contient un réglage invalide : {exc}",
                              "Le preset vient sûrement d'une autre version de Blender. Recrée-le : Fichier > "
                              "Exporter > FBX, règle les options puis « + » à côté de « Operator Presets ».") from exc
        except RuntimeError as exc:
            traceback.print_exc()
            raise ZenkaiError("export", f"Blender a échoué pendant l'export FBX : {exc}",
                              CONSOLE_HINT) from exc
        if 'FINISHED' not in result or not os.path.isfile(path):
            raise ZenkaiError("export", "L'export FBX n'a pas produit de fichier.", CONSOLE_HINT)

        _state["export_path"] = path
        _set_step("export", "DONE", path)
        return path


class ZENKAI_OT_show_help(Operator):
    """Explique ce que fait le bouton, étape par étape"""
    bl_idname = "zenkai.show_help"
    bl_label = "Comment ça marche ?"

    def execute(self, _context):
        lines = [
            "Un clic sur « Export Zenkai en 1 clic » :",
            "  1. te demande le FBX du modèle à exporter,",
            "  2. ouvre un fichier vierge (sauvegarde ton travail avant !),",
            "  3. importe le FBX de référence (rig propre Zenkai_Root),",
            "  4. importe ton modèle et le remplace sur le rig propre (With Empty Groups),",
            "  5. renomme le pivot « <modèle>_Zenkai » et le mesh pareil (+ .001),",
            "  6. ne garde qu'un modifier Armature « Zenkai_Root », frame à 0,",
            "  7. te demande le preset FBX puis où enregistrer.",
            "",
            "En cas d'erreur, l'étape en rouge dans le panneau explique quoi faire.",
        ]
        _show_popup("Zenkai Export — aide", lines, 'QUESTION')
        return {'FINISHED'}


# -----------------------------------------------------------------------------
#  INTERFACE : panneau dans la barre latérale + menu Fichier > Exporter
# -----------------------------------------------------------------------------

_STATUS_ICONS = {"PENDING": 'CHECKBOX_DEHLT', "RUNNING": 'TIME', "DONE": 'CHECKBOX_HLT', "FAILED": 'CANCEL'}


class ZENKAI_PT_export_panel(Panel):
    bl_label = "Zenkai — Export en 1 clic"
    bl_idname = "ZENKAI_PT_export_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Zenkai Export"

    def draw(self, _context):
        layout = self.layout
        prefs = _prefs()

        row = layout.row()
        row.scale_y = 1.8
        row.operator(ZENKAI_OT_one_click_export.bl_idname, icon='EXPORT')

        box = layout.box()
        box.label(text="FBX de référence (rig Zenkai_Root) :")
        if isinstance(prefs, AddonPreferences):
            box.prop(prefs, "reference_fbx", text="")
        else:
            box.label(text=prefs.reference_fbx)
        if not os.path.isfile(bpy.path.abspath(prefs.reference_fbx)):
            box.label(text="Fichier introuvable : corrige le chemin.", icon='ERROR')

        steps = _state.get("steps")
        if steps:
            box = layout.box()
            box.label(text="Dernier lancement :", icon='SORTTIME')
            col = box.column(align=True)
            for key, label in STEPS:
                status, _detail = steps[key]
                sub = col.row()
                sub.alert = status == "FAILED"
                sub.label(text=label, icon=_STATUS_ICONS[status])

            err = _state.get("error")
            if err is not None:
                ebox = layout.box()
                ebox.alert = True
                ebox.label(text=f"Erreur : {STEP_LABELS.get(err.step, err.step)}", icon='ERROR')
                for line in _wrap(err.message, 42):
                    ebox.label(text=line)
                if err.hint:
                    ebox.label(text="Comment corriger :", icon='INFO')
                    for line in _wrap(err.hint, 42):
                        ebox.label(text=line)

            for warning in _state.get("warnings", []):
                for i, line in enumerate(_wrap(warning, 42)):
                    layout.label(text=line, icon='ERROR' if i == 0 else 'BLANK1')

            if _state.get("export_path"):
                done = layout.box()
                done.label(text="Exporté :", icon='CHECKMARK')
                for line in _wrap(_state["export_path"], 42):
                    done.label(text=line)

        if _resolve_rig() is not None:
            layout.operator(ZENKAI_OT_choose_preset.bl_idname, text="Ré-exporter (autre preset / dossier)",
                            icon='FILE_REFRESH')
        layout.operator(ZENKAI_OT_show_help.bl_idname, icon='QUESTION')


def _menu_export(self, _context):
    self.layout.operator(ZENKAI_OT_one_click_export.bl_idname, text="Zenkai — Export en 1 clic (.fbx)",
                         icon='EXPORT')


CLASSES = (
    ZENKAI_AP_preferences,
    ZENKAI_OT_one_click_export,
    ZENKAI_OT_pick_target,
    ZENKAI_OT_choose_preset,
    ZENKAI_OT_export_fbx,
    ZENKAI_OT_show_help,
    ZENKAI_PT_export_panel,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.TOPBAR_MT_file_export.append(_menu_export)


def unregister():
    bpy.types.TOPBAR_MT_file_export.remove(_menu_export)
    for timer in (_timer_open_blank_file, _timer_build_rig):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
