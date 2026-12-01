using UnityEngine;

public class PreservedStaticBatch : MonoBehaviour
{
	public int firstSubMesh;

	public int subMeshCount;

	private void Awake()
	{
		if (subMeshCount > 0 && TryGetComponent<MeshRenderer>(out var mr) && !mr.isPartOfStaticBatch)
		{
			StaticSceneOptimizer.SetStaticBatchInfo(mr, firstSubMesh, subMeshCount);
			if (TryGetComponent<MeshFilter>(out var mf) && mf.sharedMesh != null && firstSubMesh >= 0 && firstSubMesh + subMeshCount <= mf.sharedMesh.subMeshCount)
			{
				Bounds b = mf.sharedMesh.GetSubMesh(firstSubMesh).bounds;
				for (int i = 1; i < subMeshCount; i++)
				{
					b.Encapsulate(mf.sharedMesh.GetSubMesh(firstSubMesh + i).bounds);
				}
				if (b.size.sqrMagnitude > 0f)
				{
					mr.bounds = b;
				}
			}
		}
	}
}
