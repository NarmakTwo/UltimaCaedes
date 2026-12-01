using System;
using System.Collections.Generic;
using System.Reflection;
using SettingsMenu.Components.Pages;
using Unity.Collections.LowLevel.Unsafe;
using Unity.Mathematics;
using UnityEngine;
using UnityEngine.ProBuilder;
using UnityEngine.Rendering;

[ExecuteInEditMode]
[ConfigureSingleton(SingletonFlags.NoAutoInstance)]
[DefaultExecutionOrder(int.MaxValue)]
public class StaticSceneOptimizer : MonoSingleton<StaticSceneOptimizer>
{
	public enum BakingMode
	{
		Stationary = 0
	}

	private struct VertexData
	{
		public Vector3 position;

		public half4 normal;

		public Color32 color;

		public half2 uv0;

		public half4 mainAtlasRect;

		public half4 blendAtlasRect;

		public float lightData;
	}

	public struct LightData
	{
		public Vector4 lightPosition_attenX;

		public Vector4 lightDir_attenY;

		public Vector4 lightColor_attenZ;
	}

	public struct FullLightData
	{
		public Vector4 lightPosition_shadowFormat;

		public Vector4 lightAtten_shadowIndex;

		public Vector4 lightDir_shadowStrength;

		public Vector4 lightColor;

		public Matrix4x4 viewMatrix;

		public Matrix4x4 projectionMatrix;
	}

	public BakingMode bakeMode;

	[Space(10f)]
	[SerializeField]
	private StaticSceneData bakedDataAsset;

	[SerializeField]
	private List<Texture2D> devTexturesToSpot = new List<Texture2D>();

	[SerializeField]
	public List<Type> ignoreTypes = new List<Type>
	{
		typeof(Skull),
		typeof(EnemyIdentifier),
		typeof(SpawnEffect),
		typeof(Animator),
		typeof(NewMovement),
		typeof(IgnoreSceneOptimizer),
		typeof(Torch),
		typeof(FinalDoor),
		typeof(FinalRoom),
		typeof(Joint),
		typeof(SimpleMeshCombiner),
		typeof(MovingPlatform),
		typeof(ChessPiece),
		typeof(BaitItem),
		typeof(ScrollingTexture),
		typeof(AnimatedTexture),
		typeof(BloodAbsorber)
	};

	[HideInInspector]
	[SerializeField]
	private int ignoreCount;

	public bool warnNonStaticLights = true;

	public bool warnLightInGoreZone;

	public bool warnNonStaticObjects;

	public bool warnWrongObjectLayers;

	public bool warnNotUsingMasterShader;

	public bool warnMismatchedShaderKeywords;

	public bool warnMissingMeshFilter;

	public bool warnMissingMesh;

	public bool warnSubmeshIssues;

	public bool warnOddNegativeScaling;

	public bool randomColorAtlas;

	[HideInInspector]
	[SerializeField]
	private BakingMode currentBakedMode;

	[HideInInspector]
	[SerializeField]
	public Light[] globalLights;

	[HideInInspector]
	[SerializeField]
	public List<MeshRenderer> staticMRends = new List<MeshRenderer>();

	[HideInInspector]
	[SerializeField]
	private int bakedTextureCount;

	[HideInInspector]
	[SerializeField]
	private bool nothingBaked = true;

	[HideInInspector]
	[SerializeField]
	private bool isDirty = true;

	[HideInInspector]
	[SerializeField]
	private bool uv0Baked;

	[HideInInspector]
	[SerializeField]
	private bool uv1Baked;

	private Shader masterShader;

	[HideInInspector]
	[SerializeField]
	public Material batchMaterialOutdoors;

	[HideInInspector]
	[SerializeField]
	private Material batchMaterialEnvironment;

	private int enviroLayer = 8;

	private int enviroBakedLayer = 7;

	private int outdoorLayer = 24;

	private int outdoorBakedLayer = 6;

	private List<Material> reusableMaterials = new List<Material>();

	private HashSet<int> testHashes = new HashSet<int>();

	private ComputeBuffer cbMRLightIndices;

	private ComputeBuffer cbGlobalLightsData;

	private ComputeBuffer cbGlobalFullLightsData;

	private RenderTexture directionalShadows;

	private RenderTexture pointSpotShadows;

	private List<string> testKeywords = new List<string>(32);

	private List<Light> testLights = new List<Light>(100);

	private List<MeshRenderer> tempMRends = new List<MeshRenderer>(100);

	private List<Color> reusableColors = new List<Color>();

	private List<Vector3> reusablePositions = new List<Vector3>();

	private List<Vector3> reusableNormals = new List<Vector3>();

	private readonly string VERTEX_LIGHTING = "VERTEX_LIGHTING";

	private readonly string VERTEX_BLENDING = "VERTEX_BLENDING";

	private readonly string FOG_OFF = "_FOG_OFF";

	private readonly string FOG_ON = "_FOG_ON";

	public bool usedComputeShadersAtStart = true;

	private List<string> failureReasons = new List<string>();

	private Transform[] lightTransforms;

	private bool[] lightIsDirectionalBools;

	private Vector3[] lightAttens;

	private LightData[] lightDataArray;

	private Texture2D webLightIndicesTex;

	private Texture2D webLightDataTex;

	private Color[] webLightDataPixels;

	private int webLightIndicesW;

	private int webLightIndicesH;

	private int webLightCount;

	private static readonly Action<Renderer, int, int> s_SetStaticBatchInfo = (Action<Renderer, int, int>)typeof(Renderer).GetMethod("SetStaticBatchInfo", BindingFlags.Instance | BindingFlags.NonPublic).CreateDelegate(typeof(Action<Renderer, int, int>));

	[HideInInspector]
	[SerializeField]
	private bool bakeCompleted => !nothingBaked;

	public static void SetStaticBatchInfo(Renderer renderer, int firstSubMesh, int subMeshCount)
	{
		s_SetStaticBatchInfo(renderer, firstSubMesh, subMeshCount);
	}

	private void SetupMaterial(bool isBaking = false)
	{
		if (usedComputeShadersAtStart)
		{
			batchMaterialOutdoors.DisableKeyword("NO_COMPUTE");
			batchMaterialEnvironment.DisableKeyword("NO_COMPUTE");
			batchMaterialOutdoors.DisableKeyword("WEBGL_TEX_LIGHTS");
			batchMaterialEnvironment.DisableKeyword("WEBGL_TEX_LIGHTS");
		}
		else
		{
			batchMaterialOutdoors.EnableKeyword("NO_COMPUTE");
			batchMaterialEnvironment.EnableKeyword("NO_COMPUTE");
			bool hasWebLights = HasWebLightData();
			if (hasWebLights)
			{
				batchMaterialOutdoors.EnableKeyword("WEBGL_TEX_LIGHTS");
				batchMaterialEnvironment.EnableKeyword("WEBGL_TEX_LIGHTS");
			}
			else
			{
				batchMaterialOutdoors.DisableKeyword("WEBGL_TEX_LIGHTS");
				batchMaterialEnvironment.DisableKeyword("WEBGL_TEX_LIGHTS");
			}
		}
		LocalKeyword[] enabledKeywords = batchMaterialEnvironment.enabledKeywords;
		foreach (LocalKeyword localKeyword in enabledKeywords)
		{
			Debug.LogWarning($"enviro keyword: {localKeyword}");
		}
		enabledKeywords = batchMaterialOutdoors.enabledKeywords;
		foreach (LocalKeyword localKeyword2 in enabledKeywords)
		{
			Debug.LogWarning($"outdoor keyword: {localKeyword2}");
		}
		if (!isBaking && !(bakedDataAsset == null))
		{
			if (bakedDataAsset.mainTexAtlas != null)
			{
				batchMaterialOutdoors.SetTexture("_MainTex", bakedDataAsset.mainTexAtlas);
				batchMaterialEnvironment.SetTexture("_MainTex", bakedDataAsset.mainTexAtlas);
			}
			if (bakedDataAsset.blendTexAtlas != null)
			{
				batchMaterialOutdoors.SetTexture("_BlendTex", bakedDataAsset.blendTexAtlas);
				batchMaterialEnvironment.SetTexture("_BlendTex", bakedDataAsset.blendTexAtlas);
			}
			else
			{
				Debug.LogWarning("No atlas texture exists for the scene!");
			}
			batchMaterialEnvironment.renderQueue = 2050;
			batchMaterialOutdoors.renderQueue = 2050;
		}
	}

	private void Start()
	{
		if (Application.isPlaying)
		{
			usedComputeShadersAtStart = !SettingsMenu.Components.Pages.GraphicsSettings.disabledComputeShaders;
			FixPosition();
			SetupMaterial();
			SetupMeshes();
			if (usedComputeShadersAtStart)
			{
				InitializeGlobalBuffer();
			}
			else
			{
				InitializeWebLightTextures();
			}
		}
	}

	private void FixPosition()
	{
		base.transform.SetParent(null);
		base.transform.SetPositionAndRotation(Vector3.zero, Quaternion.identity);
		base.transform.localScale = Vector3.one;
	}

	private bool HasWebLightData()
	{
		return !nothingBaked && bakedDataAsset != null && globalLights != null && globalLights.Length > 0 && bakedDataAsset.mrLightIndices != null && bakedDataAsset.mrLightIndices.Count > 0;
	}

	private void SetupMeshes()
	{
		for (int i = 0; i < staticMRends.Count; i++)
		{
			MeshRenderer meshRenderer = staticMRends[i];
			if (meshRenderer == null)
			{
				continue;
			}
			if (meshRenderer.TryGetComponent<ProBuilderMesh>(out var component))
			{
				UnityEngine.Object.Destroy(component);
			}
			Bounds bounds = meshRenderer.bounds;
			ushort index = bakedDataAsset.mrMeshIndices[i];
			Mesh bakedMesh = bakedDataAsset.bakedMeshes[index];
			meshRenderer.GetComponent<MeshFilter>().sharedMesh = bakedMesh;
			int firstSubMesh = bakedDataAsset.firstSubMesh[i];
			SetStaticBatchInfo(meshRenderer, firstSubMesh, 1);
			GameObject gameObject = meshRenderer.gameObject;
			int layer = gameObject.layer;
			reusableMaterials.Clear();
			reusableMaterials.Add((layer == 24) ? batchMaterialOutdoors : batchMaterialEnvironment);
			meshRenderer.SetSharedMaterials(reusableMaterials);
			if (usedComputeShadersAtStart || HasWebLightData())
			{
				if (layer == enviroLayer)
				{
					gameObject.layer = enviroBakedLayer;
				}
				if (layer == outdoorLayer)
				{
					gameObject.layer = outdoorBakedLayer;
				}
			}
			if (bakedMesh != null && firstSubMesh >= 0 && firstSubMesh < bakedMesh.subMeshCount)
			{
				Bounds subBounds = bakedMesh.GetSubMesh(firstSubMesh).bounds;
				if (subBounds.size.sqrMagnitude > 0f)
				{
					bounds = subBounds;
				}
			}
			meshRenderer.bounds = bounds;
		}
	}

	private void Update()
	{
	}

	private void LateUpdate()
	{
		if (!Application.isPlaying)
		{
			return;
		}
		if (usedComputeShadersAtStart && SystemInfo.supportsComputeShaders)
		{
			UpdateLightBuffer();
		}
		else if (webLightDataTex != null)
		{
			UpdateWebLightTextures();
		}
	}

	public void UpdateRain(bool doEnable)
	{
		if (doEnable)
		{
			batchMaterialOutdoors.EnableKeyword("RAIN");
		}
		else
		{
			batchMaterialOutdoors.DisableKeyword("RAIN");
		}
	}

	private void InitLightCaches(bool stripBakedLayers)
	{
		int num = globalLights.Length;
		lightTransforms = new Transform[num];
		lightIsDirectionalBools = new bool[num];
		lightAttens = new Vector3[num];
		for (int i = 0; i < num; i++)
		{
			Light light = globalLights[i];
			if (light == null)
			{
				continue;
			}
			if (stripBakedLayers)
			{
				light.gameObject.AddComponent<CancellationTokenHelper>().destroyCancellationToken.Register(delegate
				{
					light = null;
				});
			}
			lightTransforms[i] = light.transform;
			LightType type = light.type;
			bool flag = type == LightType.Directional;
			lightIsDirectionalBools[i] = flag;
			bool flag2 = type == LightType.Spot;
			float num3 = light.spotAngle * (MathF.PI / 180f);
			float x = (flag2 ? Mathf.Cos(num3 / 2f) : (-1f));
			float y = (flag2 ? (1f / Mathf.Max(Mathf.Cos(num3 / 4f) - Mathf.Cos(num3 / 2f), 0.0001f)) : 1f);
			float z = (flag ? 0f : light.range);
			lightAttens[i] = new Vector3(x, y, z);
			if (stripBakedLayers)
			{
				light.cullingMask &= ~((1 << enviroBakedLayer) | (1 << outdoorBakedLayer));
			}
		}
	}

	private void ComputeLightVectors(int i, out Vector4 posAttX, out Vector4 dirAttY, out Vector4 colRng)
	{
		Light light = globalLights[i];
		if (light == null || !light.isActiveAndEnabled)
		{
			posAttX = Vector4.zero;
			dirAttY = Vector4.zero;
			colRng = new Vector4(-1000f, 0f, 0f, 0f);
			return;
		}
		Transform transform = lightTransforms[i];
		if (transform == null)
		{
			transform = light.transform;
			lightTransforms[i] = transform;
		}
		Vector3 forward = transform.forward;
		Vector3 atten = lightAttens[i];
		if (lightIsDirectionalBools[i])
		{
			posAttX = new Vector4(0f - forward.x, 0f - forward.y, 0f - forward.z, atten.x);
			dirAttY = new Vector4(0f, 0f, 0f, atten.y);
		}
		else
		{
			Vector3 position = transform.position;
			posAttX = new Vector4(position.x, position.y, position.z, atten.x);
			dirAttY = new Vector4(0f - forward.x, 0f - forward.y, 0f - forward.z, atten.y);
		}
		Color color = light.color;
		float intensity = light.intensity;
		colRng = new Vector4(color.r * intensity, color.g * intensity, color.b * intensity, atten.z);
	}

	private void InitializeGlobalBuffer()
	{
		if (nothingBaked)
		{
			base.enabled = false;
			return;
		}
		int num = globalLights.Length;
		int stride = UnsafeUtility.SizeOf<LightData>();
		cbGlobalLightsData = new ComputeBuffer(num, stride, ComputeBufferType.Structured, ComputeBufferMode.SubUpdates);
		Shader.SetGlobalBuffer("_GlobalLightData", cbGlobalLightsData);
		cbMRLightIndices = new ComputeBuffer(bakedDataAsset.mrLightIndices.Count, 4, ComputeBufferType.Structured);
		cbMRLightIndices.SetData(bakedDataAsset.mrLightIndices);
		Shader.SetGlobalBuffer("_GlobalLightIndices", cbMRLightIndices);
		InitLightCaches(stripBakedLayers: true);
	}

	private void InitializeWebLightTextures()
	{
		if (!HasWebLightData())
		{
			return;
		}
		InitLightCaches(stripBakedLayers: true);
		webLightCount = globalLights.Length;
		int count = bakedDataAsset.mrLightIndices.Count;
		webLightIndicesW = 256;
		webLightIndicesH = (count + webLightIndicesW - 1) / webLightIndicesW;
		webLightIndicesTex = new Texture2D(webLightIndicesW, webLightIndicesH, TextureFormat.RFloat, mipChain: false, linear: true)
		{
			name = "WebGlobalLightIndices",
			filterMode = FilterMode.Point,
			wrapMode = TextureWrapMode.Clamp
		};
		Color[] idxPixels = new Color[webLightIndicesW * webLightIndicesH];
		for (int i = 0; i < count; i++)
		{
			idxPixels[i] = new Color(bakedDataAsset.mrLightIndices[i], 0f, 0f, 1f);
		}
		webLightIndicesTex.SetPixels(idxPixels);
		webLightIndicesTex.Apply(updateMipmaps: false, makeNoLongerReadable: true);

		webLightDataTex = new Texture2D(3, webLightCount, TextureFormat.RGBAFloat, mipChain: false, linear: true)
		{
			name = "WebGlobalLightData",
			filterMode = FilterMode.Point,
			wrapMode = TextureWrapMode.Clamp
		};
		webLightDataPixels = new Color[3 * webLightCount];
		UpdateWebLightTextures();
		Shader.SetGlobalTexture("_GlobalLightIndicesTex", webLightIndicesTex);
		Shader.SetGlobalTexture("_GlobalLightDataTex", webLightDataTex);
		Shader.SetGlobalVector("_GlobalLightParams", new Vector4(webLightIndicesW, webLightIndicesH, webLightCount, 1f));
	}

	private void UpdateWebLightTextures()
	{
		if (webLightDataTex == null || webLightDataPixels == null)
		{
			return;
		}
		for (int i = 0; i < webLightCount; i++)
		{
			ComputeLightVectors(i, out Vector4 posAttX, out Vector4 dirAttY, out Vector4 colRng);
			int row = i * 3;
			webLightDataPixels[row] = new Color(posAttX.x, posAttX.y, posAttX.z, posAttX.w);
			webLightDataPixels[row + 1] = new Color(dirAttY.x, dirAttY.y, dirAttY.z, dirAttY.w);
			webLightDataPixels[row + 2] = new Color(colRng.x, colRng.y, colRng.z, colRng.w);
		}
		webLightDataTex.SetPixels(webLightDataPixels);
		webLightDataTex.Apply(updateMipmaps: false, makeNoLongerReadable: false);
		Shader.SetGlobalTexture("_GlobalLightIndicesTex", webLightIndicesTex);
		Shader.SetGlobalTexture("_GlobalLightDataTex", webLightDataTex);
		Shader.SetGlobalVector("_GlobalLightParams", new Vector4(webLightIndicesW, webLightIndicesH, webLightCount, 1f));
	}

	private unsafe void UpdateLightBuffer()
	{
		if (cbGlobalLightsData == null)
		{
			return;
		}
		int num = globalLights.Length;
		LightData* unsafeBufferPointerWithoutChecks = (LightData*)NativeArrayUnsafeUtility.GetUnsafeBufferPointerWithoutChecks(cbGlobalLightsData.BeginWrite<LightData>(0, num));
		for (int i = 0; i < num; i++)
		{
			ComputeLightVectors(i, out Vector4 posAttX, out Vector4 dirAttY, out Vector4 colRng);
			unsafeBufferPointerWithoutChecks[i].lightPosition_attenX = posAttX;
			unsafeBufferPointerWithoutChecks[i].lightDir_attenY = dirAttY;
			unsafeBufferPointerWithoutChecks[i].lightColor_attenZ = colRng;
		}
		cbGlobalLightsData.EndWrite<LightData>(num);
	}

	public void GetSurfaceType(MeshRenderer mRend)
	{
		int num = staticMRends.IndexOf(mRend);
		Debug.Log($"found {mRend} at index {num}");
	}

	private void OnDestroy()
	{
		if (cbGlobalLightsData != null)
		{
			cbMRLightIndices.Release();
		}
		if (cbGlobalLightsData != null)
		{
			cbGlobalLightsData.Release();
		}
		if (webLightIndicesTex != null)
		{
			UnityEngine.Object.Destroy(webLightIndicesTex);
		}
		if (webLightDataTex != null)
		{
			UnityEngine.Object.Destroy(webLightDataTex);
		}
	}
}
