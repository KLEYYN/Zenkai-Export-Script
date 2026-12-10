# Zenkai — Export en 1 clic

*Auteur : **KLEYYN***, pour Blender 4.2 et plus (testé sur Blender 5.2).

Cet addon prend un vêtement ou une armure (un FBX), le place sur le rig propre **Zenkai_Root** et l'exporte en FBX prêt pour le jeu. **Tout se fait en un seul bouton.**

---

## 1. Installation (une seule fois)

1. Dans Blender, ouvre **Édition > Préférences > Add-ons**.
2. Clique sur la petite flèche **⌄** en haut à droite, puis sur **Installer depuis le disque…** (*Install from Disk…*).
3. Choisis le fichier **`zenkai_export_1_clic.py`** de ce dossier.
4. Vérifie que la case **« Zenkai — Export en 1 clic »** est cochée.
5. *(Si ce PC n'a pas le disque E:)* Déplie l'addon et, dans **FBX de référence**, indique où se trouve
   `SK_CHR_Man_Armor_06_Zenkai.FBX`.

> Il faut aussi que l'addon **« Import-Export: FBX format »** soit activé (c'est le cas par défaut).

---

## 2. Utilisation

1. **Sauvegarde ton travail** (Ctrl+S). Le script ouvre un fichier vierge.
2. Dans la vue 3D, appuie sur **N** et ouvre l'onglet **« Zenkai Export »**.
   *(Le bouton est aussi dans **Fichier > Exporter > Zenkai — Export en 1 clic**.)*
3. Clique sur **Export Zenkai en 1 clic**.
4. Dans l'explorateur, choisis le **FBX du modèle** à exporter (ex : `w_kiri_hoshigaki_kid.fbx`).
5. Le script fait tout le travail tout seul (voir plus bas), puis une fenêtre s'ouvre :
   choisis ton **preset d'export FBX** et clique sur **OK**.
6. L'explorateur s'ouvre **dans le dossier du modèle importé**, avec le nom déjà rempli
   (`<modèle>_Zenkai.fbx`). Valide : c'est exporté ✅

Le preset choisi est retenu pour la prochaine fois.
Pour ré-exporter le même modèle (avec un autre preset ou dans un autre dossier), clique sur
**Ré-exporter**. Tu n'as pas besoin de tout relancer.

---

## 3. Ce que fait le script, étape par étape

| # | Étape | Détail |
|---|-------|--------|
| 1 | Vérifications | Le FBX de référence et le modèle existent, l'addon FBX est actif. |
| 2 | Fichier vierge | Ouvre un nouveau fichier et retire tout ce qu'il contient par défaut (cube, caméra, lumière…). |
| 3 | Import référence | Importe `SK_CHR_Man_Armor_06_Zenkai.FBX` (pivot > Zenkai_Root > mesh). |
| 4 | Import cible | Importe le modèle que tu as choisi. |
| 5 | Mesh de référence | Supprime le mesh lié au rig de référence (on ne garde que son rig propre). |
| 6 | Ancien rig | *Clear Parent and Keep Transformation* sur la cible, puis supprime son ancien rig. |
| 7 | Liaison | Lie la cible au rig propre **Zenkai_Root** avec **With Empty Groups**. |
| 8 | Renommage | Pivot → `<nom de la cible>_Zenkai`, mesh → même nom (Blender ajoute `.001`, c'est normal). |
| 9 | Modifier | Supprime l'ancien modifier Armature (vide) et ne garde qu'un modifier **Zenkai_Root**. |
| 10 | Frames | Frame courante = 0 et Start = 0. |
| 11 | Sélection | Sélectionne pivot + rig + mesh, avec le **mesh en sélection active**. |
| 12 | Preset | Te demande quel preset d'export FBX utiliser (presets trouvés dans **ton** Blender). |
| 13 | Export | Te demande la destination puis exporte le FBX. |

Résultat attendu dans l'Outliner :

```
Collection
└─ w_kiri_hoshigaki_kid_Zenkai        (pivot)
   └─ Zenkai_Root                     (rig)
      └─ w_kiri_hoshigaki_kid_Zenkai.001   (mesh, modifier « Zenkai_Root »)
```

**Rien n'est touché avant que tu aies choisi le modèle.** Si tu annules l'explorateur, ton fichier
actuel reste tel quel.

---

## 4. En cas de problème

* Le panneau **Zenkai Export** affiche chaque étape : ☑ faite, ⏱ en cours, ✖ **en erreur** (en rouge).
* En cas d'erreur, une fenêtre explique **ce qui s'est passé** et **comment corriger**.
  Le même message reste affiché en rouge dans le panneau.
* Pour le détail technique : **Fenêtre > Afficher/Masquer la console système**. Toutes les lignes
  commencent par `[Zenkai Export]`.

| Message | Solution |
|---------|----------|
| *FBX de référence introuvable* | Dans le panneau, corrige le chemin du champ « FBX de référence ». |
| *L'import/export FBX de Blender n'est pas activé* | Préférences > Add-ons > coche « FBX format ». |
| *Le modèle choisi ne contient aucun mesh* | Tu as choisi le mauvais FBX. |
| *Aucun preset FBX trouvé* | Fichier > Exporter > FBX, règle les options, puis clique sur **+** à côté de « Operator Presets ». |
| *Le preset contient un réglage invalide* | Le preset vient d'une autre version de Blender : recrée-le. |
| *Le fichier existant est verrouillé* | Le FBX est ouvert ailleurs (Unreal…) : ferme-le ou change de nom. |

**Cas particuliers gérés :**
* Si le modèle contient **plusieurs meshes**, ils sont tous liés au rig. Le nom du pivot vient
  alors du nom du fichier.
* Si le modèle **n'a pas de rig**, il est quand même lié à Zenkai_Root (avec des groupes vides),
  et un avertissement s'affiche.
* Si le nom finit déjà par `_Zenkai`, le suffixe n'est pas ajouté une deuxième fois.
* Le suffixe `_Zenkai` se change dans les préférences de l'addon.
