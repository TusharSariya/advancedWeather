# Per-feature recommendations

All 99 entries are proposed follow-up changes. They do not authorize implementation or establish acceptance of unavailable products. See the [browser findings](findings.md) for evidence and limitations, the [view register](views.md) for proposed destinations and the [shared workflows](workflows.md) for scope.

| Review | Exact registered name | Panel ID | Recommendation |
|---|---|---|---|
| S01 | Shared map shell | Shared workflow | Surround the map with a collapsible layer picker, a persistent local clock and an inspector on demand. Fit town labels within the remaining visible area. |
| S02 | Cloud cover | Shared workflow | Fit the active forecast crop. Use a fixed cloud scale and keep level, source, statistic and member visible through time changes. |
| S03 | Wind | Shared workflow | Show vector direction and speed scale. Use speed labels when direction is absent. Keep the wind example outside the forecast picker. |
| S04 | Humidity | Shared workflow | Label percentages with RH to distinguish humidity from cloud cover. A pinned source stays pinned when its data runs out. |
| S05 | Precipitation gap | Shared workflow | Keep precipitation discoverable with a keyboard-readable missing accumulation explanation. An unavailable layer has no zero value. |
| S06 | Temperature and dew point | Shared workflow | Use consistent display units with native units in details. Keep temperature and dew point distinct and name any remaining background when the selected field disappears. |
| S07 | Combined weather and time | Shared workflow | Reserve space for wind arrows before placing numeric labels. On narrow screens collapse the detailed legend to a compact key and provide the full table on demand. |
| R01 | Weather · Provider forecast | m3-cloud | Keep actual playback and pause. Preserve the time, date and layer identity while the user scrolls. |
| R02 | Weather · HRDPS weather layers | m4-hrdps | Use one forecast clock. Keep the field picker near the top and identify the layer still drawn when a field is unavailable. |
| R03 | Weather · WeatherNext 3 · members | m4-wn3-display | Show ensemble mean first. Make a selected member and its time limits obvious and retain it when changing fields. |
| R04 | Weather · WeatherNext 3 · summaries | m4-wn3 | Preserve the existing accessible field, statistic and cell names. Combine summary and member modes in one place. |
| R05 | Trip · Optical conditions | m4-optics | Lead with the two towns and named provider codes. Put qualification details below the values without inventing a physical scale. |
| R06 | Other forecast evidence | m4-alternatives | List compatible hours in the source picker. Use provider-specific coordinates and a separate matched-hour comparison table. |
| R07 | CAMS column aerosols | m4-source-10 | Show available times in local time with a UTC equivalent. Give each aerosol band a readable label. |
| R08 | Atmosphere · FireWork smoke guidance | m4-source-11 | Show retirement and availability before the field choice. Distinguish column and near-surface smoke. |
| R09 | Evidence · Satellite scans | m4-satellite | Visually separate the satellite sample from forecast shading. Fit the scan and show acquisition time, channel and units together. |
| R10 | Evidence · GOES ABI cloud products | m4-source-07 | Make the scan footprint and coverage mask unmistakable. Keep imagery separate from the background forecast by default. |
| R11 | Satellite · GOES night diagnostics | m4-source-08 | Replace an empty enabled scan picker with an explicit no-scan state. Identify which layer remains visible. |
| R12 | GOES archive scans | m4-source-42 | Open a chosen archive scan at its sample extent. Shorten time labels and keep full provenance expandable. |
| R13 | Replay · SatWeave historical imagery | m4-source-09 | Keep the dated imagery archive independent of the forecast. Offer a filmstrip only for available scans. |
| R14 | Weather · Station evidence | m4-observations | Keep station distance and observation age by the trace. Label time ticks and provide a keyboard path from a station. |
| R15 | Stations · METAR and TAF | m4-source-12 | Explain the observation and terminal forecast distinction with separate availability indicators. |
| R16 | Replay · Historical station records | m4-source-13 | Preserve station and date validation while separating archival coverage from forecast time. |
| R17 | Stations · Offshore buoys | m4-source-40 | Show buoy availability beside the measurement control. Use station points and traces only for qualified observations. |
| R18 | Stations · Upper air profiles | m4-source-14 | Place the launch time and station controls above a vertical profile. Identify gaps before showing the forecast background. |
| R19 | Replay · ERA5 historical climate | m4-source-41 | Name the baseline statistic and show a compact yearly distribution with sample count, years and missing dates. |
| R20 | Site · Terrain coverage | m4-terrain | Pair a selected bearing with its elevation profile and survey gaps. Keep source details expandable. |
| R21 | Site · Regional terrain | m4-source-31 | Link regional and fine coverage at one bearing. Move long coordinates below the comparison. |
| R22 | Site · Building coverage | m4-source-32 | Select building footprints directly at street scale. Keep a searchable alternative to lists of opaque IDs and flag uncertain heights. |
| R23 | Site · WorldCover land classes | m4-source-48 | Make the categorical land-cover key and selected transect readable without competing forecast shading. |
| R24 | Terrain · Terrain horizon | horizon | Synchronize horizon angle with a visible bearing on the map. Surface uncertainty beside the profile. |
| R25 | Lighting · Directional lighting | m4-lighting | Show a directional wedge linked to distance bars. Round the primary reading and explain an empty sector immediately. |
| R26 | Lighting · Black Marble daily radiance | m4-source-33 | Link daily satellite radiance to the chosen location and date. Preserve unknown for missing cells. |
| R27 | Lighting · VIIRS long-term lights | m4-source-34 | Keep the named composite controls near their results. Keep period and sample count visible beside each directional result. |
| R28 | Lighting · Snow and lighting context | m4-source-49 | Lead with the snow index date and quality key. Keep unmatched lighting explicit and put raw provenance behind details. |
| R29 | Sites · Session pins | pins | Offer Compare when two session pins are selected. Preserve both during navigation and explain that reload clears them. |
| R30 | M4 · Dated sky geometry | m4-sky | Show the sky cursor separately from the forecast clock and explain when they can link. List valid hours when a target changes. |
| R31 | Sky · Sky dome | dome | Keep the dome and orientation key together. Make space for the chart as the user changes site. |
| R32 | Sky · Target catalogue | targets | Keep target search and recovery. Show catalogue and epoch beside the selection with actions to use it in Sky or Trip. |
| R33 | Sky · SIMBAD object search | m4-source-20 | Display catalogue availability at search entry. Disable target selection when no qualified record exists. |
| R34 | Sky · Minor planets | m4-source-22 | Use the same target search for minor planets. Distinguish an unresolved orbit from a resolved target without current positions. |
| R35 | Sky · Gaia reference stars | m4-source-43 | Fold Gaia into target search. Show catalogue readiness before offering coordinates or a handoff. |
| R36 | Sky · Eclipse path and contacts | m4-source-18 | Lead with path availability and disable unsupported event actions. Show contact times only with qualified data. |
| R37 | Sky · Eclipse uncertainty | m4-source-19 | Keep reference material with the eclipse path and event window. Mark unavailable predictions separately from geometry explanations. |
| R38 | Sky · Meteor shower calendar | m4-source-21 | Use a calendar with local viewing windows and a link to the radiant. Show an explicit edition gap when records are absent. |
| R39 | Sky · Occultation predictions | m4-source-44 | Keep the path action disabled when a dated prediction is absent. Put site and date near that explanation. |
| R40 | Sky · Satellite elements and passes | m4-source-45 | Show element age and pass coverage before a propagation action. Preserve the disabled state for missing elements. |
| R41 | Evidence · Aurora evidence | m4-aurora | Lead with aurora validity and both towns. Put the setup form behind the summary and use a polar overview for regional coverage. |
| R42 | Aurora · Solar wind drivers | m4-source-24 | Use aligned driver charts with named axes and gap markers. Put diagnostic text under details. |
| R43 | Aurora · St. John’s magnetometer | m4-source-26 | Show whether station records exist before offering a trace. Keep instrument and age visible when a trace is available. |
| R44 | Replay · Historical OMNI | m4-source-27 | Separate archive interval selection from live drivers and the forecast clock. Preserve interval validation. |
| R45 | Aurora · SWPC forecast bulletins | m4-source-25 | Use separate three-hour and daily validity bars. Make the daily index label consistent with its source definition. |
| R46 | Aurora · CME arrival outlook | m4-source-46 | Keep the arrival window and coverage status together. Preserve invalid interval handling. |
| R47 | Aurora · Observatory camera coverage | m4-source-28 | Map camera coverage only when inventory and calibration support it. Separate current coverage from historical imagery. |
| R48 | Aurora · Community aurora reports | m4-source-29 | Keep absence of reports distinct from evidence of absence. Explain why report symbols are unavailable. |
| R49 | Replay · Historical aurora reports | m4-source-47 | Keep archive coverage and forecast time separate. Show interval validation next to the archive inputs. |
| R50 | Trip · Routes and access | m4-routes | Keep fictional journey examples clearly labelled. Show travel, setup and uncertainty per destination before route diagnostics. |
| R51 | Trip · Road restrictions | m4-source-35 | Show dated restrictions beside the affected segment. Display unknown status immediately when there is no matched record. |
| R52 | Trip · Ferry crossings | m4-source-36 | Put sailing and terminal coverage by the crossing window. Preserve unknowns and validate both time boundaries. |
| R53 | Site · Park access | m4-source-37 | Show gate evidence beside arrival and return time. Keep fictional intervals separate from real access decisions. |
| R54 | Trip · Route geometry | m4-source-50 | Group missing route geometry and return-leg requirements with the actual journey. Keep readiness unknown for missing evidence. |
| R55 | Trip · Traffic comparison | m4-source-51 | Place traffic delay next to the matched route baseline and departure. Missing delay is never zero. |
| R56 | Trip · Road camera coverage | m4-source-52 | Use route-segment camera coverage markers only with qualified metadata. Identify unobserved segments. |
| R57 | Trip · Time gained and missed | outcomes | Use aligned departure, setup, observing and return rows. Avoid wrapping times and values in narrow table cells. |
| R58 | Trip · Trip timeline | timeline | Put tick marks and stage names on a shared timeline. Keep the full inputs expandable. |
| R59 | Sites · Compare sites | compare | Give place comparison a full-width view with the same hours and units for every place. Keep simulations in Examples. |
| R60 | Sites · Site details | details | Prioritize weather and time in the site inspector. Distinguish no selection from a location outside coverage. |
| R61 | Sites · Sites to trip | sitedemo | Keep the trip action near the site choices and clear stale validation messages on reset. |
| R62 | Source catalogue | m4-api | Show the number of matching sources and a no-results state. Restore query, scroll and focus when returning from details. |
| R63 | Sites · Origin & limits | evidence | Link origin and limits directly to the selected layer. Include age, expiry, cache status and a clear return to the same selection. |
| R64 | Weather · WeatherNext 3 · native source | m4-source-01 | Show which native hours and statistics are available before the user changes a model. Keep partial runs explicit. |
| R65 | Forecast · WeatherNext run readiness | m4-source-02 | Place readiness beside model choice. Label a previous inspection separately when a new query fails. |
| R66 | Forecast · Canadian ensembles | m4-source-06 | Explain unavailable runs before the field list. Confirm that an unavailable selection leaves the map unchanged. |
| R67 | M4 · Time and reference frame | m4-source-17 | Put time and reference frame explanations inside the sky inspector. Keep missing-sample recovery visible. |
| R68 | Trip · Validation quality | m4-validation | Move validation diagnostics under data details. Preserve unknown outcomes and limitations after access denial. |
| R69 | Display · Night display | themes | Retain theme preference and keyboard focus. Apply night display consistently to the raster and key or offer a numeric fallback. |
| R70 | Private instruments | m4-source-15 | Keep fictional instrument controls isolated from public navigation. Pair opt-in status with visible clearing controls. |
| R71 | Private paired outcomes | m4-source-38 | Keep method-specific denominators. Distinguish clearing a fictional view from durable withdrawal and require a defined re-entry policy. |
| R72 | Private trip timeline | m4-source-53 | Put planned and actual times together. Keep the fictional status visible when scrolling. |
| R73 | Weather · Weather blend | blend | Move simulated blending into Examples. Keep the simulation label visible as controls scroll. |
| R74 | Weather · Cloud, fog & visibility | cloud | Keep the missing cloud-deck exercise and field legends inside Examples. Label the scene before opening. |
| R75 | Weather · Wind movement | wind | Put the animation example under Examples. Make forecast wind the first wind choice. |
| R76 | Weather · Temperature & observing conditions | scalars | Group scalar examples by quantity with visible units and unknown states. Keep the simulated source visible. |
| R77 | Weather · Time & altitude | profiles | Show the surface and height plots together. Put accessible sample tables below the plots. |
| R78 | Weather · Compare weather | weatherdemo | Show comparison results before advanced controls and keep the simulation warning above the fold. |
| R79 | Trip · Access & departure | access | Put departure outcomes first. Distinguish eligibility at the frozen decision time from current evidence expiry. |
| R80 | Trip · Journey passage weather | route | Wait for example trip state before entering journey weather. Offer the missing prerequisite as an action. |
| R81 | Trip · Complete trip walkthrough | tripdemo | Make Return to map restore the originating forecast, including its selected hour. Keep navigation to the example site picker separate. |
| R82 | Trip · Frozen Jupiter trip | replay | Keep the frozen trip next to its route and timing context. Preserve the existing selected-hour return. |
| R83 | Display · Evidence guide | kit | Open the evidence guide over the active forecast. Tell the user before switching to an example scene. |
| R84 | M3 · Observing methods | m3-observing | Offer observing methods as an explicitly labelled example. Keep unsupported inputs unknown across method changes. |
| R85 | Weather · Satellite laboratory | m3-satellite | Keep the simulation badge and scan validity readable at narrow widths. Preserve the forecast hour on return. |
| R86 | Site · Site evidence | m3-site-panel | Keep retained, simulated and unknown evidence distinguishable beside the selected site. Preserve unresolved permission status. |
| R87 | Sky · Sun & Moon | light | Omit degree symbols from unavailable angles. Keep the simulated tracks separate from calculated positions. |
| R88 | Sky · Sky event demonstration | skydemo | Keep the event exercise separate from computed positions. Keep town and event window visible together. |
| R89 | Terrain · Obstacles & glare | obstacles | Keep the clearance warning with the diagram and use plain language for unknown angular extent. |
| R90 | Terrain · 3D terrain inset | relief | Put the 3D view before optional controls. Use a compact toolbar, persistent simulation label and text fallback for missing strips. |
| R91 | Terrain · Terrain section | section | Keep simulation status and field-specific input limits beside the section. Explain what needs correcting when a value fails validation. |
| R92 | Terrain · Terrain comparison demo | terraindemo | Put terrain evidence above optional controls. Preserve unknown sectors and separate example geometry from surveyed inputs. |
