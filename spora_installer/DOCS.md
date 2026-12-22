# Spora installer

> **By invitation for now.** Anyone can install this app, but only invited Spora
> homes can link their Home Assistant today.

This app puts the **Spora** integration into your Home Assistant, so you do not
have to copy files or sign in to GitHub.

## What it does

1. Copies the Spora integration into Home Assistant's `custom_components` folder.
2. Shows a notification asking you to restart Home Assistant.
3. After the restart, makes Spora appear under **Settings → Devices & services**
   as *Discovered*. Choose **Add**, then sign in to Spora and pick your home.
4. Waits until Spora is linked (a day at most), then stops. **"Stopped" is this
   app's normal state**: it runs only to install or update Spora. It also starts
   with your machine, and stops at once when Spora is already linked.

## Updating Spora

Update this app, press **Start**, then restart Home Assistant when the
notification asks you to.

## What Spora does in your home

Spora receives the list of this home's sensors of the kinds it supports – with their names, Home Assistant ids, kinds and rooms – the devices they belong to and your Energy setup, so you can choose which ones it follows. The list is sent again after changes and when Spora asks for it. Readings, and up to 90 days of their history, are sent only for the sensors you choose. Spora only reads: it never controls anything.

In detail:

- **The kinds Spora supports:** temperature, humidity, power and energy sensors;
  doors, windows, motion and presence; lights and switches. Sensors of other kinds
  are not listed and their readings are never sent – except that your Energy setup
  names the sensors it uses (for example gas or water meters and prices).
- **The list:** for each sensor of those kinds – including ones hidden or turned
  off in Home Assistant, marked as such – its name, its Home Assistant id (for
  example `sensor.living_room_temperature`), kind, unit, room and the integration
  it comes from, plus details Home Assistant keeps about it: its category, whether
  it is a group or has long-term statistics, and the type of its integration and
  whether that integration is built into Home Assistant; for the devices those
  sensors belong to, their name, maker, model, room, Home Assistant id, integration
  and type; the names of all your rooms and floors (and the floors' levels); your
  Energy setup as configured in Home Assistant (which can include gas and water
  meters, energy prices and the meter ids your energy provider's integration
  uses); and Home Assistant's version, time zone and temperature unit.
- **When the list is sent:** when you link Spora, after a restart, about a minute
  after any change to Home Assistant's lists of entities, devices, rooms or floors,
  after a change to your Energy setup, and whenever Spora asks for it again.
- **For Hue, Sonos, Shelly and SmartThings devices** also the device's identifier
  from that brand (for some brands derived from the device's network address),
  used to spot a device Spora already follows through that brand.
- **Readings:** only for the sensors you choose in the Spora app – the value, its
  time, unit and room, bundled about once a minute (the first ones within five
  minutes of your choice), plus up to 90 days of their hourly history, once.
- **A check-in every five minutes** with the versions of Home Assistant and of
  the integration.

## Removing

Uninstalling this app does not remove Spora. To remove Spora, uninstall this app
first (it would put Spora back when your machine starts), delete Spora under
**Settings → Devices & services**, then delete the `custom_components/spora`
folder and restart Home Assistant.

---

# Installateur Spora

> **Sur invitation pour l'instant.** Tout le monde peut installer cette
> application, mais seules les maisons Spora invitées peuvent relier leur Home
> Assistant aujourd'hui.

Cette application installe l'intégration **Spora** dans votre Home Assistant,
sans copier de fichiers ni vous connecter à GitHub.

## Ce qu'elle fait

1. Elle copie l'intégration Spora dans le dossier `custom_components` de Home Assistant.
2. Elle affiche une notification vous demandant de redémarrer Home Assistant.
3. Après le redémarrage, Spora apparaît dans **Paramètres → Appareils et services**
   comme *Découvert*. Choisissez **Ajouter**, puis connectez-vous à Spora et
   choisissez votre maison.
4. Elle attend que Spora soit relié (un jour au plus), puis s'arrête.
   **« Arrêté » est l'état normal de cette application** : elle ne fonctionne
   que pour installer ou mettre à jour Spora. Elle démarre aussi avec votre
   machine, et s'arrête aussitôt si Spora est déjà relié.

## Mettre à jour Spora

Mettez à jour cette application, appuyez sur **Démarrer**, puis redémarrez Home
Assistant quand la notification vous le demande.

## Ce que fait Spora chez vous

Spora reçoit la liste des capteurs de cette maison des types qu’il prend en charge – avec leurs noms, identifiants Home Assistant, types et pièces –, les appareils auxquels ils appartiennent et votre configuration Énergie, pour que vous choisissiez ceux qu’il suit. La liste est renvoyée après des changements et quand Spora la redemande. Les relevés, et jusqu’à 90 jours de leur historique, ne sont envoyés que pour les capteurs choisis. Spora ne fait que lire : il ne commande jamais rien.

En détail :

- **Les types que Spora prend en charge :** capteurs de température,
  d’humidité, de puissance et d’énergie ; portes, fenêtres, mouvement et
  présence ; lumières et interrupteurs. Les capteurs d’autres types ne sont pas
  listés et leurs relevés ne sont jamais envoyés – sauf que votre configuration
  Énergie nomme les capteurs qu’elle utilise (par exemple des compteurs de gaz ou
  d’eau et des prix).
- **La liste :** pour chaque capteur de ces types – y compris ceux masqués ou
  désactivés dans Home Assistant, signalés comme tels – son nom, son
  identifiant Home Assistant, son type, son unité, sa pièce et l’intégration
  dont il vient, plus des détails que Home Assistant garde à son sujet : sa
  catégorie, s’il est un groupe ou a des statistiques à long terme, le type de
  son intégration et si elle est intégrée à Home Assistant ; pour les appareils
  auxquels ces capteurs appartiennent, leur nom, marque, modèle, pièce,
  identifiant Home Assistant, intégration et type ; les noms de toutes vos
  pièces et de tous vos étages (et le niveau des étages) ; votre configuration
  Énergie telle qu’elle est dans Home Assistant (elle peut inclure des compteurs
  de gaz et d’eau, des prix de l’énergie et les identifiants de compteur
  qu’utilise l’intégration de votre fournisseur) ; et la version, le fuseau
  horaire et l’unité de température de Home Assistant.
- **Quand la liste est envoyée :** quand vous reliez Spora, après un
  redémarrage, environ une minute après tout changement dans les listes
  d’entités, d’appareils, de pièces ou d’étages de Home Assistant, après un
  changement de votre configuration Énergie, et chaque fois que Spora la
  redemande.
- **Pour les appareils Hue, Sonos, Shelly et SmartThings,** aussi
  l’identifiant de l’appareil chez cette marque (pour certaines marques, tiré de
  son adresse réseau), qui sert à repérer un appareil que Spora suit déjà par
  cette marque.
- **Relevés :** uniquement pour les capteurs choisis – la valeur, son heure,
  son unité et sa pièce, groupés environ une fois par minute (les premiers dans
  les cinq minutes suivant votre choix), plus jusqu’à 90 jours de leurs valeurs
  horaires passées, une fois.
- **Une vérification toutes les cinq minutes** avec les versions de Home
  Assistant et de l’intégration.

## Supprimer

Désinstaller cette application ne supprime pas Spora. Pour supprimer Spora,
désinstallez d'abord cette application (elle le remettrait au démarrage de votre
machine), supprimez Spora dans **Paramètres → Appareils et services**, puis
supprimez le dossier `custom_components/spora` et redémarrez Home Assistant.
