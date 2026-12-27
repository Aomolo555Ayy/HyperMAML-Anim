# Research notes: MAML widgets on HyperOS 4

These notes summarize the read-only device audit and community research that informed the implementation. They are engineering observations, not vendor documentation.

## Device findings

| Item | Value |
|---|---|
| `ro.miui.ui.version.name` | `V816` (legacy compatibility property) |
| `ro.mi.os.version.name` / code | `OS4.0` / `4` |
| Android release / SDK | `17` / `37` |
| Incremental | `OS4.0.100.1.XEOCNXM` |
| `com.miui.home` | `RELEASE-8.01.03.1032-261123-12102056-R` (801031032) |
| `com.android.thememanager` | `11.6.5.0` (11650) |
| Launcher engine | Rust MAML SDK loaded in `com.miui.home` process |
| Theme Manager engine | Legacy Java `com.miui.maml.*` classes also bundled for preview/config |

`/system_ext/lib64/librust_maml_sdk.so` (7,507,496 bytes, SHA-256 prefix `e7130121084dba31`) was mapped into the running launcher. No traditional `libmaml*.so` was found on system partitions. The preinstalled MAML widgets live in `/product/media/theme/default/maml/` and use nested ZIPs: the outer MTZ contains `description.xml`, preview images and a `widget_<span>` file that is itself a ZIP with `manifest.xml` and assets.

## Useful syntax confirmed from preinstalled widgets

- All observed roots use `frameRate="0"` when variable-rate bursts are desired.
- `FramerateController` attributes: `name`, `initPause="true"`, `loop="false"` or numeric equivalents; `<ControlPoint frameRate="..." time="..."/>`.
- `AnimationCommand target="<name>" command="play"` starts a controller or variable animation from its beginning.
- Sequence frames: `VariableAnimation` → numeric `Var` → `Image srcExp="@pathBase" srcid="int(#var)" srcidAutoRelease="#last"`.
- Buttons subscribe to `Trigger action="up"`; direct element clicks use `touchable="true"` plus a `Triggers` block.
- Root `frameRate="30"` is documented for continuous timelines; it was chosen for v2 after user feedback that the v1 looping controller felt stuttery.

## Installation research

### Theme import is not widget registration

Theme Manager contains local resource import classes and still calls `miui.drm.DrmManager.isLegal` in stock application code. The connected ROM allowed custom theme import according to the device owner, but community reports confirm that importing a third-party MAML MTZ as a theme does not make it appear in the home-screen widget picker. The launcher needs a `favorites` entry or a registered MAML widget source.

### Designer assistant route

Coolapk tutorials and widget authors use a "For Designers" build of the Smart Assistant:

1. Install the designer assistant APK.
2. Open its launcher icon.
3. Select an MTZ and size, import.
4. Long-press the home screen and add the registered widget.

Third-party MAML packages already downloaded on the tested phone live under `/data/user/0/com.miui.personalassistant/files/maml/res/<uuid>/` with `description.xml`, `meta.json`, preview images and the nested widget payload. The system launcher also keeps an extracted runtime copy under `/data/user_de/0/com.miui.home/files/maml/res/0/`.

The public Xiaomi widget tools page offers an old designer alpha. OS4-compatible versions were circulated by community authors and are tied to the Smart Assistant version; replacing the system assistant is fragile across OS updates, which motivated the direct launcher injector in this repository.

### Existing modules reviewed

- **WidgetEnhancer** (`com.lucky.mixflipouter`): imports ZIP/MTZ MAML widgets, but targets the MIX Flip external screen and `com.miui.fliphome`. Not a fit for a main-screen Xiaomi 12S.
- **Theme Import & Mix Restore** (`io.github.gkeyes.themeimport`): restores Theme Manager import and Smart Assistant catalogs on 18 Fold. It does not register arbitrary local MAML packages as home widgets.
- **HyperMTZ**: root MTZ theme manager for HyperOS 3; focused on themes/lockscreen, not launcher MAML widgets.

### Direct launcher injection

A 2024 Coolapk tutorial for adding a removed tablet widget described unzipping a MAML package into `com.miui.home/files/maml/res/0/` and inserting rows into a SQLite launcher database. On the tested OS4 build the database and schema have changed (Flutter/Rust launcher, `launcher4x6.db`, extra `product_id`, MAML-specific span fields), but the same principle worked: clone the shape of a native `itemType=19` row, provide the cached runtime resource tree, and restart HOME. See [INJECTOR.md](INJECTOR.md).

## References

- Xiaomi MAML grammar (official): <https://zhuti.designer.xiaomi.com/docs/grammar/>
- Xiaomi Widget Studio manual (official): <https://zhuti.designer.xiaomi.com/docs/widget-editor/userManual/>
- Xiaomi widget helper tools / designer APK page (official, old alpha): <https://zhuti.designer.xiaomi.com/docs/widget-editor/tools/>
- Coolapk homemade-widget tutorial: <https://www.coolapk.com/feed/53065965>
- Coolapk advanced-material MAML widget post: <https://www.coolapk.com/feed/74643607>
- Coolapk OS4 designer-assistant discussion: <https://www.coolapk.com/feed/74418644>
- Coolapk direct-injection tutorial for a tablet MAML widget: <https://www.coolapk.com/feed/61692312>
- WidgetEnhancer: <https://modules.lsposed.org/module/com.lucky.mixflipouter/>
