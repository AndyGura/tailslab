from library.read_blocks import ArrayBlock, DeclarativeCompoundBlock, IntegerBlock
from resources.blackbox.chunks import ChunkBlock, peek_chunk_length, records_to_chunk_end
from resources.eac.fields.misc import Point3D

# Scenery blocks of the same layout in the Black Box games: NFS HP2 PS2 (SLUS_203.62: LoaderScenery 0x14ecd0,
# ScenerySectionHeader::TreeCull 0x150378 / CullNodeRecursive 0x150528; the names of its symbol build) and NFSU
# (Speed1.exe 0x4457c0, 0x446140)


class SceneryTreeNode(DeclarativeCompoundBlock):
    block_description = "A node of the scenery's cull tree (SceneryTreeNode): a box and up to 5 children"

    class Fields(DeclarativeCompoundBlock.Fields):
        bounding_box_min = (
            Point3D(child=IntegerBlock(length=2, is_signed=True)),
            {'description': "Minimum corner of the box of the node's instances in world coordinates"},
        )
        bounding_box_max = (
            Point3D(child=IntegerBlock(length=2, is_signed=True)),
            {'description': 'Maximum corner of the box'},
        )
        children_amount = (IntegerBlock(length=2, is_signed=True), {'description': 'Amount of children, 1..5'})
        children = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=5),
            {'description': 'Children: an instance index (>= 0) or minus a node index; 0 for unused ones'},
        )


class SceneryTreeNodes(ChunkBlock):
    block_description = (
        "Cull tree of the scenery's instances: node 0 the root, every instance reached once, a node's box holds its "
        "children's. The view test walks it from the root and tests the instances of a partly visible node by their "
        'own boxes; a section without one is not drawn'
    )

    CHUNK_ID = 0x00034104

    class Fields(ChunkBlock.Fields):
        nodes = (records_to_chunk_end(SceneryTreeNode(), 24), {'description': 'Nodes'})

    def matches_chunk(self, ctx) -> bool:
        return peek_chunk_length(ctx) % 24 == 0
