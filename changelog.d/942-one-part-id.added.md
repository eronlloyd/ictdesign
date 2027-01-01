Each part of a planned hall has one id in every output: `data-id` on the drawings, the property
`ICT_Id` in IFC, the custom field `part_id` in `ictutils hall-netbox`, and the first column of a
list of parts, which `ictutils hall-bom --parts` and `planning.floor.part_list` write.
`part_list.check_ids` says which ids of one output another doesn't have.
[Find a part in every output](https://www.ictdesign.dev/howto/hall-netbox/#find-a-part-in-every-output)
shows it (#942).
