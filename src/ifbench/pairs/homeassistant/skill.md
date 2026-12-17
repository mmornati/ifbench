# hass-cli recipes

Server and token are in the environment: run `hass-cli` with no connection flags.

- Entity states: `hass-cli state list 'light.*'` (regex filter); one entity with all its
  attributes: `hass-cli -o json state get cover.office_blind`
- Areas: `hass-cli area list`; devices with their area: `hass-cli -o table device list`
- Templates are often the quickest way to answer a question; read from stdin with `-`:
  `echo "{{ area_entities('Kitchen') }}" | hass-cli template -`
  `echo "{{ states.lock | selectattr('state','eq','unlocked') | map(attribute='name') | list }}" | hass-cli template -`
- Call a service: `hass-cli service call light.turn_on --arguments entity_id=light.bed_light,brightness_pct=30`
  (several entities: call once per entity). Common services: `light.turn_on/turn_off`,
  `lock.lock/unlock`, `cover.set_cover_position` (`position=50`), `cover.open_cover/close_cover`,
  `climate.set_temperature` (`temperature=21.5`).
- After a change, check the result with `state get`: covers move for a few seconds, and a
  lock can end up `jammed` instead of `locked`.
