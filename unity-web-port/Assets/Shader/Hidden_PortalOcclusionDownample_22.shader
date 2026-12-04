Shader "Hidden/PortalOcclusionDownample" {
	Properties {
        _MainTex ("Texture", 2D) = "black" {}
	}
    SubShader
    {
        Tags { "RenderType"="Opaque" }
        Cull Off
        ZWrite Off
        ZTest Always

        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.5
            #include "UnityCG.cginc"

            sampler2D_float _MainTex;
            float4 _MainTex_TexelSize;
            sampler2D_float _PortalOcclusionData;
            float4 _PortalOcclusionData_TexelSize;
            float _PortalBitMaxValue;

            struct appdata { float4 vertex : POSITION; float2 uv : TEXCOORD0; };
            struct v2f { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.uv = v.uv;
                return o;
            }

            float4 frag(v2f i) : SV_Target
            {
                float2 uv = i.uv;
                float2 srcSize = (_MainTex_TexelSize.x > 0.0) ? _MainTex_TexelSize.zw
                               : ((_PortalOcclusionData_TexelSize.x > 0.0) ? _PortalOcclusionData_TexelSize.zw : (_ScreenParams.xy * 2.0));
                float2 dstSize = ceil(srcSize * 0.5);
                float2 ts = 1.0 / max(srcSize, float2(1.0, 1.0));
                float2 baseIdx = floor(uv * dstSize) * 2.0;
                float2 uv0 = min(baseIdx + float2(0.5, 0.5), srcSize - 0.5) * ts;
                float2 uv1 = min(baseIdx + float2(1.5, 1.5), srcSize - 0.5) * ts;
                float bitScale = (_PortalBitMaxValue > 1.0) ? _PortalBitMaxValue : 65535.0;

                float4 s0 = tex2D(_PortalOcclusionData, float2(uv0.x, uv0.y));
                float4 s1 = tex2D(_PortalOcclusionData, float2(uv1.x, uv0.y));
                float4 s2 = tex2D(_PortalOcclusionData, float2(uv0.x, uv1.y));
                float4 s3 = tex2D(_PortalOcclusionData, float2(uv1.x, uv1.y));

                uint4 u0 = (uint4)round(saturate(s0) * bitScale);
                uint4 u1 = (uint4)round(saturate(s1) * bitScale);
                uint4 u2 = (uint4)round(saturate(s2) * bitScale);
                uint4 u3 = (uint4)round(saturate(s3) * bitScale);

                uint4 combined = u0 | u1 | u2 | u3;
                return float4(combined) / bitScale;
            }
            ENDCG
        }
    }
}
