Reading every floor of a building model (`ifc.site.building_from_ifc`, and a hall's `ifc`) takes
less time the more floors it has: a building of 20 floors took 16 s and now takes 1.4 s, because
which floor a part is on is looked up once and not for every floor. The floors are the same.
